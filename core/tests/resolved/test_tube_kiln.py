from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import tube_kiln_heat, tube_kiln_report
from kilndesigner.resolved.build import geometry, kind_of, load, solid
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.solid import overlaps, pieces
from kilndesigner.resolved.stoked import StokedFiring
from kilndesigner.resolved.tube_kiln import TubeKiln, TubeKilnGeometry, build

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "resolved"
ELLINGTON = EXAMPLES / "ellington-new-hog.yaml"
ANAGAMA = EXAMPLES / "anagama-hole.yaml"
TAMBA = EXAMPLES / "tamba.yaml"
BAE = EXAMPLES / "bae-gilgama.yaml"
LA_BORNE = EXAMPLES / "la-borne.yaml"
CONRAD = EXAMPLES / "conrad-teardrop.yaml"
HOLLYWEIRD = EXAMPLES / "hollyweird.yaml"


def _variant(base: Path, **changes: Any) -> TubeKiln:
    raw = load(base).model_dump()
    for path_key, val in changes.items():
        cur: dict[str, Any] = raw
        parts = path_key.split("__")
        for seg in parts[:-1]:
            cur = cur[seg]
        if isinstance(val, str | int | float):
            cur[parts[-1]] = {"value": val, "choice": "variant"}
        else:
            cur[parts[-1]] = val
    return TubeKiln.model_validate(raw)


def test_wave3_tube_reference_kilns_and_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    """All 7 Wave 3 tube/anagama/groundhog/tunnel kilns pass build, heat, report, & sheet."""
    anagama_rep: tube_kiln_report.TubeKilnReport | None = None
    for path in (ELLINGTON, ANAGAMA, TAMBA, BAE, LA_BORNE, CONRAD, HOLLYWEIRD):
        kiln = load(path)
        assert isinstance(kiln, TubeKiln)
        kind = kind_of(kiln)
        g = geometry(kiln)
        assert isinstance(g, TubeKilnGeometry)
        built = build(kiln)
        if path in (ANAGAMA, BAE, CONRAD):
            assert overlaps(built) == []
            masonry = [p.solid for p in built.parts if p.kind not in ("bank", "damper")]
            assert len(pieces(masonry)) == 1
        elif path is TAMBA:
            assert len(built.parts) == len(solid(kiln).parts)
            assert all(
                p.material == "tatami-fireclay-brick"
                for p in built.parts
                if p.kind in ("arch", "firebox")
            )
            assert all(
                p.material == "fireclay-brick-porous-norton"
                for p in built.parts
                if p.kind == "door"
            )
        else:
            assert len(built.parts) > 500

        assert kind.loss(kiln, kiln.rating.temperature.kelvin()).total > 0.0
        assert kind.draft is not None
        assert kind.draft(kiln, kiln.rating.temperature.kelvin()) > -1e-3
        assert tube_kiln_heat.wood_settled(kiln, 1400.0).kept > 0.0

        if path in (ANAGAMA, BAE, CONRAD, TAMBA):
            fig = kind.sheet(kiln, built)
            try:
                assert isinstance(fig, Figure)
                assert label_clashes(fig) == []
                assert geometry_label_clashes(fig) == []
            finally:
                fig.clear()

        if path is not BAE:
            rep = kind.report(kiln, built)
            assert isinstance(rep, tube_kiln_report.TubeKilnReport)
            assert rep.firing.reached is True
            assert rep.empty.reached is True
            data = rep.to_dict()
            assert data["name"] == kiln.name
            assert data["firing"]["reached"] is True
            assert kiln.name in rep.markdown()
            hc = kind.heat_chart(kiln, rep)
            hc.clear()
            if path is ANAGAMA:
                anagama_rep = rep

    # Pointed vault & printed=None & "differs" heat rule coverage without 72h climb loop
    assert anagama_rep is not None
    pointed = _variant(
        CONRAD,
        chamber__vault_shape="pointed",
        printed__chamber_length=None,
        printed__chamber_width=None,
        printed__crown_height=None,
        printed__chimney_height=None,
        printed__slope_deg=None,
        firebox__stoke_width="4 in",
        firebox__air_width="4 in",
        firebox__air_count=0,
        firebox__stoke_count=0,
        chimney__height="36 in",
    )

    def _fake_fire(
        _k: TubeKiln,
        *,
        loaded: bool = True,
        paced: bool = False,
        limit_hours: float = 72.0,
    ) -> StokedFiring:
        assert anagama_rep is not None
        _ = paced, limit_hours
        return anagama_rep.firing if loaded else anagama_rep.empty

    monkeypatch.setattr(tube_kiln_heat, "fire", _fake_fire)
    rep_p = tube_kiln_report.report(pointed, build(pointed))
    monkeypatch.undo()
    assert rep_p.checks == ()
    assert any(r.verdict == "differs" for r in rep_p.rules)

    # Missing sourced specific heat guards (baffle + bagwall)
    t_kiln = load(TAMBA)
    l_kiln = load(LA_BORNE)
    assert isinstance(t_kiln, TubeKiln)
    assert isinstance(l_kiln, TubeKiln)
    b_id = t_kiln.baffles.material.text() if t_kiln.baffles else t_kiln.chamber.material.text()
    b_mat = library.material(b_id)
    fb_mat = library.material(l_kiln.firebox.material.text())

    def _no_b_heat(_id: str) -> library.Material:
        return b_mat.model_copy(update={"specific_heat": None})

    def _no_fb_heat(_id: str) -> library.Material:
        return fb_mat.model_copy(update={"specific_heat": None})

    monkeypatch.setattr(library, "material", _no_b_heat)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        tube_kiln_heat.inside(t_kiln)
    monkeypatch.setattr(library, "material", _no_fb_heat)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        tube_kiln_heat.inside(l_kiln)
    monkeypatch.undo()

    # Geometry refusal guards
    for base, patch in (
        (CONRAD, {"chamber__vault_shape": "flat"}),
        (CONRAD, {"firebox__mode": "gas"}),
        (CONRAD, {"chimney__mode": "side"}),
        (CONRAD, {"openings__side_door_side": "top"}),
        (CONRAD, {"brick__length": "0 in"}),
        (CONRAD, {"chamber__length": "0 in"}),
        (CONRAD, {"chamber__bays": 1}),
        (CONRAD, {"chamber__mid_frac": 0.9, "chamber__taper_start_frac": 0.5}),
        (CONRAD, {"chamber__slope": 60.0}),
        (CONRAD, {"firebox__length": "0 in"}),
        (TAMBA, {"firebox__inlet_count": 0}),
        (TAMBA, {"baffles__flue_count": 0}),
        (CONRAD, {"chimney__height": "0 in"}),
        (CONRAD, {"setting__tiers": 0}),
    ):
        with pytest.raises(ValueError, match=r".+"):
            TubeKilnGeometry.of(_variant(base, **patch))
