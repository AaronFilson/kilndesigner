"""End-to-end verification of resolve_spec, benchmarks, and firing across all 85 design2 specs."""

from __future__ import annotations

import json

import pytest

from kilndesigner.v2.bom import bom_from_spec
from kilndesigner.v2.geometry import geometry_preview_from_spec
from kilndesigner.v2.reference_data import reference_kiln_ids
from kilndesigner.v2.report import design_spec, design_spec_with_firing
from kilndesigner.v2.resolve import resolve_spec
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, load_spec, reference_specs
from kilndesigner.v2.statics.from_spec import statics_from_spec

ALL_DESIGN2_PATHS = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
REFERENCE_SPECS = reference_specs()


def test_resolve_spec_keeps_strict_default_false() -> None:
    fast = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    strict_rep = design_spec(fast, run_firing=False)
    assert strict_rep.resolved is False
    assert strict_rep.choices == ()
    assert any(m.path == "heat.fuel" for m in strict_rep.missing)


def test_all_85_design2_specs_resolve_and_stand() -> None:
    ref_ids = set(reference_kiln_ids())
    assert len(ref_ids) == 52
    for path in ALL_DESIGN2_PATHS:
        raw = load_spec(path)
        res = resolve_spec(raw)
        geom = geometry_preview_from_spec(res.spec)
        assert len(geom.chambers) >= 1, path.name
        st = statics_from_spec(res.spec, allow_flat_roof=True)
        assert st.all_stand is True, f"{path.name}: stands={st.stands}, missing={st.missing}"
        bom = bom_from_spec(res.spec)
        assert bom.total_volume_m3 > 0.0, path.name


def test_tatami_kilns_resolve_to_tatami_fireclay_brick() -> None:
    for kid in ("bidai", "kawaii", "tamba", "kyoto-climbing", "suzuki-kyoto"):
        res = resolve_spec(load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml"))
        roof_libs = [ly.library for rf in res.spec.roofs for lin in rf.linings for ly in lin.layers]
        assert "tatami-fireclay-brick" in roof_libs, kid
        if kid != "tamba":
            assert "clay-straw-earth-overcoat" in roof_libs, kid


@pytest.mark.slow
@pytest.mark.parametrize("kiln_id", sorted(REFERENCE_SPECS))
def test_all_52_reference_kilns_fire_and_score_benchmarks(kiln_id: str) -> None:
    assert len(REFERENCE_SPECS) == 52
    spec = REFERENCE_SPECS[kiln_id]
    report, firing = design_spec_with_firing(
        spec,
        run_firing=True,
        resolve=True,
        n_rays=800,
    )
    assert report.resolved is True, kiln_id
    assert report.statics is not None, kiln_id
    assert report.statics.all_stand is True, kiln_id
    assert report.heat is not None, kiln_id
    assert firing is not None, f"{kiln_id}: firing did not run ({report.heat.missing})"
    assert len(firing.times) >= 2, kiln_id
    assert report.spatial_cones is not None, kiln_id
    assert len(report.benchmarks) >= 1, f"{kiln_id}: missing benchmarks"
    assert report.benchmarks[0]["metric"] == "standing"
    assert report.benchmarks[0]["status"] == "match"
    serialized = json.dumps(report.to_dict(), allow_nan=False)
    assert serialized


def test_resolved_written_sizes_outlines_benchmarks_and_svg_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from kilndesigner.resolved.surface import RESOLVED_TO_DESIGN2, resolved_sheet_svg
    from kilndesigner.v2.benchmarks import (
        _signed_delta_pct,  # pyright: ignore[reportPrivateUsage]
        evaluate_benchmarks,
    )
    from kilndesigner.v2.report import V2HeatReport, V2Report, V2StaticsReport

    assert _signed_delta_pct(None, 1.0, 2.0) is None
    assert _signed_delta_pct(1.5, 1.0, 2.0) == 0.0
    assert _signed_delta_pct(2.5, 1.0, 2.0) == 25.0
    assert _signed_delta_pct(0.5, 1.0, 2.0) == -50.0
    assert _signed_delta_pct(1.0, 0.0, 0.0) is None
    assert _signed_delta_pct(-1.0, 0.0, 0.0) is None

    assert RESOLVED_TO_DESIGN2["skutt-km-1227-3"] == "example-round-electric"

    tamba = resolve_spec(REFERENCE_SPECS["tamba"]).spec
    assert tamba.chambers[0].length is not None
    assert tamba.chambers[0].length.point > 5.0
    tamba = resolve_spec(REFERENCE_SPECS["tamba"]).spec
    assert tamba.chambers[0].length is not None
    assert tamba.chambers[0].length.point > 5.0
    for kid in ("tamba", "bidai", "kawaii"):
        climbing = resolve_spec(REFERENCE_SPECS[kid]).spec
        assert any(
            ly.library == "tatami-fireclay-brick"
            for rf in climbing.roofs
            for ln in rf.linings
            for ly in ln.layers
        )

    tobe = REFERENCE_SPECS["tobe"]
    assert tobe.volume is not None
    assert tobe.volume.point > 400.0
    tobe_res = resolve_spec(tobe).spec
    assert sum((c.width.point if c.width else 0.0) for c in tobe_res.chambers) > 15.0

    conrad = resolve_spec(REFERENCE_SPECS["conrad-teardrop"]).spec
    assert conrad.chambers[0].plan == "outline"
    assert len(conrad.chambers[0].outline) >= 6

    # Cached resolved_sheet_svg hit
    svg1 = resolved_sheet_svg("skutt-km-1227-3")
    svg2 = resolved_sheet_svg("skutt-km-1227-3")
    assert svg1 == svg2
    assert "<svg" in svg1

    # Synthetic benchmark coverage for stacking_volume, cone target, firing band, cord/bundle/gal
    fake_report = V2Report(
        id="fake",
        name="Fake",
        mode="reference",
        statics=V2StaticsReport(kind="arch", stands={"cold": True, "hot": True}),
        heat=V2HeatReport(
            kind="chamber",
            numbers={"volume": 2.0, "target_temperature": 1573.15, "rated_input_kw": 25.0},
        ),
    )

    class _FakeFiring:
        times = (0.0, 26.0 * 3600.0)
        fuel_kg = 2700.0

    sample_facts: dict[str, list[dict[str, object]]] = {
        "chamber": [{"what": "stacking_volume", "value": 1.2, "unit": "m**3", "status": "printed"}],
        "heat": [
            {"what": "power", "value": 25.0, "unit": "kW", "status": "printed"},
            {"what": "cone", "value": "10", "status": "printed"},
            {"what": "firing_time", "value": [24.0, 30.0], "unit": "hr", "status": "printed"},
            {"what": "fuel_per_firing", "value": 2.0, "unit": "cord", "status": "printed"},
        ],
    }

    def _fake_facts(
        kid: str,
        group: str,
        what: str | None = None,
        statuses: tuple[str, ...] = ("printed", "derived"),
    ) -> list[dict[str, object]]:
        items = sample_facts.get(group, [])
        return [it for it in items if what is None or it.get("what") == what]

    def _fake_entry(kid: str) -> dict[str, str]:
        return {"book": "Test"}

    def _fake_burners(kid: str) -> list[tuple[float, str]]:
        return []

    monkeypatch.setattr("kilndesigner.v2.benchmarks.kiln_entry", _fake_entry)
    monkeypatch.setattr("kilndesigner.v2.benchmarks.facts_for", _fake_facts)
    monkeypatch.setattr("kilndesigner.v2.benchmarks.printed_burner_inputs", _fake_burners)

    bm1 = evaluate_benchmarks(tamba, fake_report, _FakeFiring())  # type: ignore[arg-type]
    by_m = {b.metric: b for b in bm1}
    assert by_m["chamber_volume_m3"].status == "match"
    assert by_m["chamber_volume_m3"].delta_pct == 0.0
    assert by_m["target_temp_c"].status == "match"
    assert by_m["firing_hours"].status == "match"
    assert by_m["firing_hours"].delta_pct == 0.0
    assert by_m["fuel_kg"].status == "match"

    # Tighten check: solid-fuel firing_hours at 20h is near (-16.7%), 8h is mismatch (-66.7%)
    class _NearFiring:
        times = (0.0, 20.0 * 3600.0)
        fuel_kg = 2700.0

    class _FastMismatchFiring:
        times = (0.0, 8.0 * 3600.0)
        fuel_kg = 2700.0

    bm_near = {
        b.metric: b
        for b in evaluate_benchmarks(tamba, fake_report, _NearFiring())  # type: ignore[arg-type]
    }
    assert bm_near["firing_hours"].status == "near"
    assert bm_near["firing_hours"].delta_pct == pytest.approx(-16.7)
    bm_mis = {
        b.metric: b
        for b in evaluate_benchmarks(tamba, fake_report, _FastMismatchFiring())  # type: ignore[arg-type]
    }
    assert bm_mis["firing_hours"].status == "mismatch"
    assert bm_mis["firing_hours"].delta_pct == pytest.approx(-66.7)

    sample_facts["heat"][-1] = {
        "what": "fuel_per_firing",
        "value": [100.0, 120.0],
        "unit": "bundle",
        "status": "printed",
    }
    bm2 = evaluate_benchmarks(tamba, fake_report, _FakeFiring())  # type: ignore[arg-type]
    assert {b.metric: b for b in bm2}["fuel_kg"].printed_lo > 500.0

    sample_facts["heat"][-1] = {
        "what": "fuel_per_firing",
        "value": 500.0,
        "unit": "gallon",
        "status": "printed",
    }
    bm3 = evaluate_benchmarks(tamba, fake_report, _FakeFiring())  # type: ignore[arg-type]
    assert {b.metric: b for b in bm3}["fuel_kg"].printed_lo > 1000.0


def test_tobe_resolution_and_multichamber_benchmark_scaling() -> None:
    from kilndesigner.v2.benchmarks import evaluate_benchmarks
    from kilndesigner.v2.heat.from_spec import geometry_summary_from_spec
    from kilndesigner.v2.report import V2HeatReport, V2Report, V2StaticsReport
    from kilndesigner.v2.statics.from_spec import statics_from_spec

    # Tobe multi-chamber length should not collapse single-chamber length by 7,
    # and climbing-row arch rise + height decomposition should stand cold and hot.
    tobe_res = resolve_spec(REFERENCE_SPECS["tobe"]).spec
    tobe_geom = geometry_summary_from_spec(tobe_res)
    assert 300.0 < tobe_geom.volume < 550.0
    assert statics_from_spec(tobe_res, allow_flat_roof=True).all_stand is True

    # Per-chamber printed volumes (suzuki-kyoto, kawaii, olsen-three-chamber) scale by ware chambers
    for kid, pred_v, lo_bound in (
        ("suzuki-kyoto", 75.34, 80.0),
        ("kawaii", 16.66, 17.5),
        ("olsen-three-chamber", 12.48, 10.0),
    ):
        rep_v = V2Report(
            id=kid,
            name=kid,
            mode="reference",
            statics=V2StaticsReport(kind="arch", stands={"cold": True}),
            heat=V2HeatReport(kind="wood", numbers={"volume": pred_v}),
        )
        bm = {b.metric: b for b in evaluate_benchmarks(REFERENCE_SPECS[kid], rep_v)}
        assert bm["chamber_volume_m3"].printed_lo >= lo_bound, kid
        assert bm["chamber_volume_m3"].status in ("match", "near"), kid

    # Suzuki whole-kiln fuel_per_firing selects 930 bundles rather than 75-bundle partial note
    suz_rep = V2Report(
        id="suzuki-kyoto",
        name="Suzuki",
        mode="reference",
        statics=V2StaticsReport(kind="arch", stands={"cold": True}),
        heat=V2HeatReport(kind="wood", numbers={"volume": 75.34}),
    )

    class _SuzFire:
        times = (0.0, 40.0 * 3600.0)
        fuel_kg = 9500.0

    suz_bm = {
        b.metric: b
        for b in evaluate_benchmarks(REFERENCE_SPECS["suzuki-kyoto"], suz_rep, _SuzFire())  # type: ignore[arg-type]
    }
    assert suz_bm["fuel_kg"].printed_lo > 7000.0
    assert suz_bm["fuel_kg"].status == "match"
