from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import vault_updraft_heat, vault_updraft_report
from kilndesigner.resolved.build import geometry, kind_of, load, solid
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.solid import overlaps, pieces
from kilndesigner.resolved.vault_updraft import VaultUpdraftGeometry, VaultUpdraftKiln, build

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "resolved"
FALCONE = EXAMPLES / "falcone-pompeii.yaml"
MIRAVET = EXAMPLES / "miravet.yaml"
KANNOFEN = EXAMPLES / "kannofen.yaml"


def _variant(base: Path, **changes: Any) -> VaultUpdraftKiln:
    raw = load(base).model_dump()
    for path_key, val in changes.items():
        cur: dict[str, Any] = raw
        parts = path_key.split("__")
        for seg in parts[:-1]:
            cur = cur[seg]
        cur[parts[-1]] = (
            {"value": val, "choice": "variant"} if isinstance(val, (str, int, float)) else val
        )
    return VaultUpdraftKiln.model_validate(raw)


def test_wave4_vault_updraft_kilns_and_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    """Falcone, Miravet, & Kannofen vaulted updrafts pass geometry, heat, report, & sheet."""
    for path in (FALCONE, MIRAVET, KANNOFEN):
        kiln = load(path)
        assert isinstance(kiln, VaultUpdraftKiln)
        kind = kind_of(kiln)
        g = geometry(kiln)
        assert isinstance(g, VaultUpdraftGeometry)
        built = build(kiln)
        if path is KANNOFEN:
            assert overlaps(built) == []
            assert len(pieces([p.solid for p in built.parts])) == 1
        else:
            assert len(built.parts) == len(solid(kiln).parts)

        rep = kind.report(kiln, built)
        assert isinstance(rep, vault_updraft_report.VaultUpdraftReport)
        assert rep.firing.reached is True
        assert rep.empty.reached is True
        assert rep.loss.total > 0.0
        assert kind.draft is not None
        assert kind.draft(kiln, kiln.rating.temperature.kelvin()) > -1e-3
        assert vault_updraft_heat.wood_settled(kiln, 1300.0).kept > 0.0

        data = rep.to_dict()
        assert data["name"] == kiln.name
        assert data["firing"]["reached"] is True
        assert kiln.name in rep.markdown()

        if path in (MIRAVET, KANNOFEN):
            fig = kind.sheet(kiln, built)
            try:
                assert isinstance(fig, Figure)
                assert label_clashes(fig) == []
                assert geometry_label_clashes(fig) == []
            finally:
                fig.clear()
        hc = kind.heat_chart(kiln, rep)
        hc.clear()

    # Printed=None + cold variant triggers empty checks tuple and "differs" branch
    no_pr = _variant(
        KANNOFEN,
        printed__chamber_width=None,
        printed__chamber_length=None,
        printed__crown_height=None,
        printed__below_height=None,
        printed__exit_count=None,
        chamber__height_front="72 in",
        chamber__height_back="72 in",
        chamber__crown_front="96 in",
        chamber__crown_back="96 in",
        firebox__mouth_width="6 in",
    )
    rep_np = vault_updraft_report.report(no_pr, build(no_pr))
    assert rep_np.checks == ()
    assert any(r.verdict == "differs" for r in rep_np.rules)

    # Doorless front-exit variant exercises no-door branch cleanly
    no_door = _variant(KANNOFEN, openings__door_face="none")
    assert len(build(no_door).parts) > 0

    # Missing sourced specific_heat guard
    k_kiln = load(KANNOFEN)
    assert isinstance(k_kiln, VaultUpdraftKiln)
    fl_mat = library.material(k_kiln.chamber.floor_material.text())

    def _no_heat(_id: str) -> library.Material:
        return fl_mat.model_copy(update={"specific_heat": None})

    monkeypatch.setattr(library, "material", _no_heat)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        vault_updraft_heat.inside(k_kiln)
    monkeypatch.undo()

    # Geometry refusal guards
    for patch in (
        {"brick__length": "0 in"},
        {"chamber__width": "0 in"},
        {"chamber__crown_front": "36 in"},
        {"chamber__bays": 1},
        {"firebox__mouth_width": "0 in"},
        {"openings__floor_flue_count": 0},
        {"openings__exit_count": 0},
        {"setting__tiers": 0},
    ):
        with pytest.raises(ValueError, match=r".+"):
            VaultUpdraftGeometry.of(_variant(KANNOFEN, **patch))
