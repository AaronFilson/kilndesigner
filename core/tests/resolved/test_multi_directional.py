from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import (
    multi_directional,
    multi_directional_heat,
    multi_directional_report,
)
from kilndesigner.resolved.build import geometry, kind_of, load, solid
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.multi_directional import (
    MultiDirectionalGeometry,
    MultiDirectionalKiln,
    build,
)
from kilndesigner.resolved.solid import overlaps, pieces

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "resolved"
CHURCH = EXAMPLES / "church-skaelskor.yaml"
FIREWORKS = EXAMPLES / "fireworks-edmonton.yaml"


def _variant(base: Path, **changes: Any) -> MultiDirectionalKiln:
    raw = load(base).model_dump()
    for path_key, val in changes.items():
        cur: dict[str, Any] = raw
        parts = path_key.split("__")
        for seg in parts[:-1]:
            cur = cur[seg]
        cur[parts[-1]] = (
            {"value": val, "choice": "variant"} if isinstance(val, (str, int, float)) else val
        )
    return MultiDirectionalKiln.model_validate(raw)


def test_wave5_multi_directional_kilns_and_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    """Church (Skælskør) & Fireworks (Edmonton) crossing groin-vault twin kilns pass end-to-end."""
    for path in (CHURCH, FIREWORKS):
        kiln = load(path)
        assert isinstance(kiln, MultiDirectionalKiln)
        kind = kind_of(kiln)
        g = geometry(kiln)
        assert isinstance(g, MultiDirectionalGeometry)
        built = build(kiln)
        if path is CHURCH:
            assert overlaps(built) == []
            masonry = [p.solid for p in built.parts if p.kind != "damper"]
            assert len(pieces(masonry)) == 1
        else:
            assert len(built.parts) == len(solid(kiln).parts)

        rep = kind.report(kiln, built)
        assert isinstance(rep, multi_directional_report.MultiDirectionalReport)
        assert rep.firing.reached is True
        assert rep.empty.reached is True
        assert rep.loss.total > 0.0
        assert kind.draft is not None
        assert kind.draft(kiln, kiln.rating.temperature.kelvin()) > -1e-3
        assert multi_directional_heat.wood_settled(kiln, 1400.0).kept > 0.0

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

    # Printed checks omitted -> empty checks tuple + rules cover failure branch gracefully if cold
    no_pr = _variant(
        CHURCH,
        printed__zone_size=None,
        printed__crown_height=None,
        printed__anagama_chimney_width=None,
        printed__groundhog_exit_count=None,
    )
    rep_np = multi_directional_report.report(no_pr, build(no_pr))
    assert rep_np.checks == ()

    # Cold/oversized loss triggers "differs" branch in rule check cleanly without raising
    cold = _variant(
        CHURCH,
        zone__wall_height="60 in",
        zone__crown_height="78 in",
        firebox__stoke_width="4 in",
        firebox__air_width="4 in",
        chimneys__height="36 in",
    )
    rep_cold = multi_directional_report.report(cold, build(cold))
    assert any(r.verdict == "differs" for r in rep_cold.rules)

    # Missing sourced specific heat guard
    c_kiln = load(CHURCH)
    assert isinstance(c_kiln, MultiDirectionalKiln)
    mat = library.material(c_kiln.zone.floor_material.text())
    no_heat = mat.model_copy(update={"specific_heat": None})

    def _no_heat(_id: str) -> library.Material:
        return no_heat

    monkeypatch.setattr(library, "material", _no_heat)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        multi_directional_heat.inside(c_kiln)
    monkeypatch.undo()

    # Geometry refusal guards
    for patch in (
        {"firebox__groundhog_side": "front"},
        {"brick__length": "0 in"},
        {"zone__size": "0 in"},
        {"zone__crown_height": "18 in"},
        {"firebox__anagama_length": "0 in"},
        {"firebox__door_width": "0 in"},
        {"chimneys__groundhog_flue_count": 0},
        {"setting__tiers": 0},
    ):
        with pytest.raises(ValueError, match=r".+"):
            MultiDirectionalGeometry.of(_variant(CHURCH, **patch))

    assert multi_directional.__name__.endswith("multi_directional")
