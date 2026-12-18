"""Tests for v2 reference cohort benchmarking and interpolation/extrapolation analysis."""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from kilndesigner.v2.builder import BuilderDraft, BuilderWallLayer, yaml_from_draft
from kilndesigner.v2.heat.from_spec import geometry_summary_from_spec
from kilndesigner.v2.reference_cohort import (
    CohortMetricComparison,
    ReferenceProfile,
    _arch_rise_span_ratio,  # pyright: ignore[reportPrivateUsage]
    _build_metric,  # pyright: ignore[reportPrivateUsage]
    _cone_ordinal,  # pyright: ignore[reportPrivateUsage]
    _finite,  # pyright: ignore[reportPrivateUsage]
    _flue_area_m2,  # pyright: ignore[reportPrivateUsage]
    _infer_draft_kind,  # pyright: ignore[reportPrivateUsage]
    _infer_fuel_kind,  # pyright: ignore[reportPrivateUsage]
    _printed_firing_hours,  # pyright: ignore[reportPrivateUsage]
    _printed_fuel_kg,  # pyright: ignore[reportPrivateUsage]
    _quantile,  # pyright: ignore[reportPrivateUsage]
    _rated_input_kw,  # pyright: ignore[reportPrivateUsage]
    _score_neighbor,  # pyright: ignore[reportPrivateUsage]
    _select_cohort,  # pyright: ignore[reportPrivateUsage]
    _wall_thickness_m,  # pyright: ignore[reportPrivateUsage]
    build_reference_profile,
    evaluate_reference_cohort,
    reference_catalog,
)
from kilndesigner.v2.report import (
    V2HeatReport,
    V2Report,
    design_spec,
    design_spec_with_firing,
)
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    BurnersSpec,
    ChamberSpec,
    ElementsSpec,
    FlueSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OilDripSpec,
    load_spec,
)


def test_reference_catalog_loads_fast_and_matches_spot_checks() -> None:
    reference_catalog.cache_clear()
    t0 = time.perf_counter()
    catalog = reference_catalog()
    elapsed = time.perf_counter() - t0
    assert elapsed < 1.0
    assert len(catalog) == 52
    by_id = {p.kiln_id: p for p in catalog}
    assert by_id["groundhog-basic"].fuel_kind == "wood"
    assert by_id["groundhog-basic"].volume_m3 > 1.0
    assert by_id["kahler-salt"].fuel_kind == "gas"
    assert by_id["olsen-crossdraft-36"].draft_kind == "cross"
    assert by_id["olsen-oil-drip"].fuel_kind == "oil"
    assert by_id["kato-coal"].fuel_kind == "coal"
    for p in catalog:
        assert p.volume_m3 > 0.0, p.kiln_id

    for kid in ("groundhog-basic", "kahler-salt", "tobe", "olsen-oil-drip", "tamba"):
        built = build_reference_profile(load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml"))
        assert built.kiln_id == by_id[kid].kiln_id
        assert built.volume_m3 == pytest.approx(by_id[kid].volume_m3, rel=1e-4)
        assert built.fuel_kind == by_id[kid].fuel_kind
        assert built.to_dict()["kiln_id"] == kid


def test_evaluate_reference_cohort_leave_one_out_and_user_regimes(tmp_path: Path) -> None:
    # Leave-one-out check on a reference kiln
    ols_spec = load_spec(DEFAULT_DESIGN2_DIR / "olsen-crossdraft-36.yaml")
    rep_ref, fire_ref = design_spec_with_firing(
        ols_spec,
        run_firing=True,
        resolve=True,
        n_rays=200,
    )
    assert rep_ref.reference_cohort is not None
    neighbor_ids = [n["kiln_id"] for n in rep_ref.reference_cohort["neighbors"]]
    assert "olsen-crossdraft-36" not in neighbor_ids
    assert rep_ref.reference_cohort["cohort_size"] >= 3
    assert len(rep_ref.reference_cohort["metrics"]) >= 3

    # Well-sized user gas downdraft kiln -> inside or near envelope
    layer = BuilderWallLayer(material="ifb-k26", thickness_m=0.1143, library="ifb-k26")
    normal_draft = BuilderDraft(
        id="user-normal-gas",
        name="User Normal Gas Kiln",
        shape="rectangle",
        length_m=1.1,
        width_m=0.9,
        height_m=0.9,
        roof_form="vault",
        roof_profile="circular-segment",
        arch_rise_m=0.22,
        wall_layers=(layer, layer),
        crown_layers=(layer,),
        floor_layers=(layer,),
        heating_kind="gas",
        fuel_kind="propane",
        burner_count=4,
        burner_rating_w=45_000.0,
        chimney_height_m=3.2,
        chimney_width_m=0.23,
        chimney_depth_m=0.23,
        draft_kind="down",
        target_cone="10",
        firing_time_hr=10.0,
        restraint_by="tie-rods",
    )
    p_norm = tmp_path / "normal.yaml"
    p_norm.write_text(yaml_from_draft(normal_draft), encoding="utf-8")
    spec_norm = load_spec(p_norm)
    rep_norm = design_spec(spec_norm, run_firing=False, resolve=True)
    assert rep_norm.reference_cohort is not None
    metrics_norm = {m["metric"]: m for m in rep_norm.reference_cohort["metrics"]}
    assert "power_density_kw_m3" in metrics_norm
    assert metrics_norm["power_density_kw_m3"]["regime"] in ("interpolated", "near_envelope")

    # Grossly overpowered & over-tall user kiln -> extrapolated
    over = BuilderDraft(
        id="user-overpowered",
        name="User Overpowered Kiln",
        shape="rectangle",
        length_m=1.1,
        width_m=0.9,
        height_m=0.9,
        roof_form="vault",
        roof_profile="circular-segment",
        arch_rise_m=0.95,
        wall_layers=(BuilderWallLayer(material="ifb-k26", thickness_m=0.05, library="ifb-k26"),),
        crown_layers=(layer,),
        floor_layers=(layer,),
        heating_kind="gas",
        fuel_kind="propane",
        burner_count=4,
        burner_rating_w=600_000.0,
        chimney_height_m=12.0,
        chimney_width_m=0.23,
        chimney_depth_m=0.23,
        draft_kind="down",
        target_cone="10",
        firing_time_hr=0.5,
        restraint_by="tie-rods",
    )
    p_over = tmp_path / "over.yaml"
    p_over.write_text(yaml_from_draft(over), encoding="utf-8")
    rep_over = design_spec(load_spec(p_over), run_firing=False, resolve=True)
    assert rep_over.reference_cohort is not None
    assert rep_over.reference_cohort["envelope_status"] == "extrapolated"
    metrics_over = {m["metric"]: m for m in rep_over.reference_cohort["metrics"]}
    assert metrics_over["power_density_kw_m3"]["regime"] == "extrapolated_high"
    assert metrics_over["firing_hours"]["regime"] == "extrapolated_low"
    assert metrics_over["wall_thickness_mm"]["regime"] == "extrapolated_low"

    # Near-envelope electric kiln check
    elec_spec = load_spec(DEFAULT_DESIGN2_DIR / "template-electric-front-loader.yaml")
    rep_elec = design_spec(elec_spec, run_firing=False, resolve=True)
    assert rep_elec.reference_cohort is not None
    cohort_direct = evaluate_reference_cohort(elec_spec, rep_elec, fire_ref)
    assert cohort_direct.neighbors
    assert geometry_summary_from_spec(elec_spec).volume > 0.0
    assert pytest.approx(rep_elec.reference_cohort["cohort_size"]) == cohort_direct.cohort_size


def test_reference_cohort_edge_helpers_and_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _cone_ordinal(None) == 10.0
    assert _cone_ordinal("06") == -5.0
    assert _cone_ordinal("05") == -4.0
    assert _cone_ordinal("Cone 8") == 8.0
    assert _cone_ordinal("bad-cone") == 10.0
    assert _quantile([4.2], 0.5) == pytest.approx(4.2)
    assert _build_metric("m", "L", "u", 1.0, [("a", 1.0)], ("a", "b", "c", "d")) is None
    assert (
        _build_metric("m", "L", "u", float("nan"), [("a", 1.0)] * 3, ("a", "b", "c", "d")) is None
    )
    m_near = _build_metric(
        "m",
        "L",
        "u",
        10.0,
        [("a", 1.0), ("b", 5.0), ("c", 5.0), ("d", 5.0), ("e", 10.0)],
        ("interp", "near", "low", "high"),
    )
    assert isinstance(m_near, CohortMetricComparison)
    assert m_near.regime == "near_envelope"

    tiny_elec = load_spec(DEFAULT_DESIGN2_DIR / "example-round-electric.yaml")
    # Exercise fuel inference & flue/input helper branches cleanly
    empty_spec = replace(
        tiny_elec,
        elements=(),
        burners=(),
        fuels=(),
        oil_drips=(),
        chambers=(),
        roofs=(),
        chimneys=(),
        flues=(
            FlueSpec(
                "f0", None, (), (), None, None, None, None, None, None, None, None, None, None
            ),
            FlueSpec(
                "f1",
                None,
                (),
                (),
                None,
                None,
                None,
                None,
                None,
                Band(0.1, 0.1, 0.1),
                None,
                None,
                None,
                None,
            ),
            FlueSpec(
                "f2",
                None,
                (),
                (),
                None,
                Band(0.2, 0.2, 0.2),
                Band(0.3, 0.3, 0.3),
                None,
                None,
                None,
                None,
                None,
                None,
                None,
            ),
            FlueSpec(
                "f3",
                None,
                (),
                (),
                None,
                None,
                None,
                None,
                Band(0.2, 0.2, 0.2),
                None,
                None,
                None,
                None,
                None,
            ),
        ),
        firing=None,
        climb=Band(1.0, 1.0, 1.0),
    )
    assert _infer_fuel_kind(empty_spec) == "wood"
    assert _infer_draft_kind(empty_spec, "wood") == "climbing"
    assert _flue_area_m2(empty_spec) == pytest.approx(0.1 + 0.06 + 3.14159265 * 0.01, rel=1e-4)

    # _rated_input_kw fallback branches (elements voltage*current, empty elements, burners, oil)
    el_vc = ElementsSpec(
        name="e",
        surfaces=(),
        count=None,
        power=None,
        voltage=Band(240.0, 240.0, 240.0),
        current=Band(40.0, 40.0, 40.0),
        breaker=None,
        alloy=None,
    )
    el_empty = ElementsSpec(
        name="e0",
        surfaces=(),
        count=None,
        power=None,
        voltage=None,
        current=None,
        breaker=None,
        alloy=None,
    )
    assert _rated_input_kw(replace(empty_spec, elements=(el_vc,))) == pytest.approx(9.6)
    assert _rated_input_kw(replace(empty_spec, elements=(el_empty,))) is None
    unmodelled_burner = replace(
        empty_spec,
        burners=(
            BurnersSpec(
                name="b",
                fires=None,
                burner_type=None,
                count=Band(2.0, 2.0, 2.0),
                rating=Band(30e3, 30e3, 30e3),
                pressure=None,
                ports=(),
                fuel=None,
                model=None,
            ),
        ),
    )
    assert _rated_input_kw(unmodelled_burner) == pytest.approx(60.0)
    zero_burner = replace(
        empty_spec,
        burners=(BurnersSpec("b0", None, None, None, None, None, (), None, None),),
    )
    assert _rated_input_kw(zero_burner) is None
    el_pow_nomodel = replace(
        empty_spec,
        fuels=(FuelSpec("unknown", "unknown-fuel", (), None, None, None, None),),
        elements=(
            ElementsSpec("ep", (), None, Band(5000.0, 5000.0, 5000.0), None, None, None, None),
        ),
    )
    assert _rated_input_kw(el_pow_nomodel) == pytest.approx(5.0)

    def _ret_none(*_args: Any, **_kwargs: Any) -> None:
        return None

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("kilndesigner.v2.reference_cohort.rated_fuel_from_spec", _ret_none)
        assert _rated_input_kw(
            replace(
                empty_spec,
                elements=(
                    ElementsSpec(
                        "ep2", (), None, Band(5000.0, 5000.0, 5000.0), None, None, None, None
                    ),
                ),
            )
        ) == pytest.approx(5.0)
        mp.setattr("kilndesigner.v2.reference_cohort.fuel_from_spec", _ret_none)
        assert _rated_input_kw(
            replace(
                empty_spec,
                elements=(
                    ElementsSpec(
                        "ep3", (), None, Band(4000.0, 4000.0, 4000.0), None, None, None, None
                    ),
                ),
            )
        ) == pytest.approx(4.0)
    assert _rated_input_kw(
        replace(
            empty_spec,
            fuels=(FuelSpec("wood", "wood", (), None, None, None, None),),
            elements=(
                ElementsSpec("ep4", (), None, Band(3000.0, 3000.0, 3000.0), None, None, None, None),
            ),
        )
    ) == pytest.approx(3.0)
    unmodelled_oil = replace(
        empty_spec,
        fuels=(FuelSpec("oil", "oil", (), None, None, None, None),),
        oil_drips=(OilDripSpec("o", None, None, None, Band(1, 1, 1), Band(1e-5, 1e-5, 1e-5)),),
    )
    assert _rated_input_kw(unmodelled_oil) is None

    # Synthetic ReferenceProfile + cohort fallback paths
    base_p = ReferenceProfile(
        kiln_id="ref-a",
        name="Ref A",
        citation="Book",
        fuel_kind="gas",
        draft_kind="down",
        roof_form="vault",
        chambers=1,
        volume_m3=1.0,
        wall_thickness_m=0.23,
        arch_rise_span_ratio=0.2,
        rated_input_kw=100.0,
        power_density_kw_m3=100.0,
        chimney_height_m=3.0,
        chimney_height_ratio=3.0,
        flue_area_m2=0.05,
        target_cone="10",
        target_temp_c=1285.0,
        printed_firing_hours=(8.0, 10.0),
        printed_fuel_kg=(50.0, 80.0),
    )
    score, traits = _score_neighbor(
        fuel_kind="wood",
        draft_kind="climbing",
        roof_form="flat",
        volume_m3=1.1,
        cone="6",
        cand=replace(base_p, draft_kind="cross"),
    )
    assert score > 0.0
    assert traits
    score0, _ = _score_neighbor(
        fuel_kind="wood",
        draft_kind="down",
        roof_form="flat",
        volume_m3=0.0,
        cone="6",
        cand=base_p,
    )
    assert score0 >= 0.0
    label_small, pool_small = _select_cohort(
        (base_p, replace(base_p, kiln_id="ref-b")),
        exclude_id="other",
        fuel_kind="coal",
        draft_kind="up",
        ranked=[(0.5, ("t",), base_p)],
    )
    assert label_small == "nearest masonry reference kilns"
    assert len(pool_small) == 1

    # Helper edge branches (_finite, _infer_*, _wall_thickness_m, oil rate, _printed_firing_hours)
    assert _finite(Band(-1.0, -1.0, -1.0)) is None
    assert _infer_fuel_kind(tiny_elec) == "electric"
    assert (
        _infer_fuel_kind(
            replace(empty_spec, fuels=(FuelSpec("c", "coal", (), None, None, None, None),))
        )
        == "coal"
    )
    assert _infer_draft_kind(replace(empty_spec, climb=None), "wood") == "down"
    ch_layers = ChamberSpec(
        "c",
        "rectangle",
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        (),
        None,
        None,
        (),
        (
            LiningSpec(
                "w",
                ("all",),
                None,
                None,
                None,
                (LayerSpec("m", "m", None, Band(0.11, 0.11, 0.11), None, None),),
                None,
                None,
            ),
        ),
        (),
        None,
        None,
    )
    assert _wall_thickness_m(replace(empty_spec, chambers=(ch_layers,))) == pytest.approx(0.11)
    with pytest.MonkeyPatch.context() as mp:

        class _FakeOilFuel:
            hhv = 0.0
            net_dry = 40_000_000.0

        def _fake_oil_fn(*_args: Any, **_kwargs: Any) -> _FakeOilFuel:
            return _FakeOilFuel()

        mp.setattr("kilndesigner.v2.reference_cohort.fuel_from_spec", _fake_oil_fn)
        mp.setattr("kilndesigner.v2.reference_cohort.rated_fuel_from_spec", _ret_none)
        oil_kw = _rated_input_kw(
            replace(
                empty_spec,
                oil_drips=(
                    OilDripSpec("o", None, None, None, Band(1, 1, 1), Band(1e-6, 1e-6, 1e-6)),
                ),
            )
        )
        assert oil_kw is not None
        assert oil_kw > 0.0

    # _printed_fuel_kg and _printed_firing_hours branches (gallon, cord, bundle, unknown, 0-span)
    def _gal_facts(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return [{"value": 100.0, "unit": "gallon", "status": "printed"}]

    def _mixed_fuel_facts(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return [
            {"value": 0.0, "unit": "kg", "status": "printed"},
            {"value": "bad-str", "unit": "bundle", "status": "printed"},
            {"value": 5.0, "unit": "liter", "status": "printed"},
            {"value": ["bad", "val"], "unit": "bundle", "status": "printed"},
            {"value": [10.0, 20.0], "unit": "bundle", "status": "printed"},
            {"value": 2.0, "unit": "cord", "status": "printed"},
        ]

    def _hr_facts(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        return [
            {"value": 0.0, "unit": "hr", "status": "printed"},
            {"value": 12.0, "unit": "hr", "status": "printed"},
        ]

    def _none_target(_s: KilnSpec) -> tuple[None, None]:
        return (None, None)

    def _cone_facts(
        _kid: str, cat: str, key: str | None = None, *_args: Any, **_kwargs: Any
    ) -> list[dict[str, Any]]:
        if cat == "heat" and key == "cone":
            return [{"value": None}, {"value": ["8", "10"], "status": "printed"}]
        return []

    monkeypatch.setattr("kilndesigner.v2.reference_cohort.facts_for", _gal_facts)
    assert _printed_fuel_kg("fake", True) == pytest.approx((192.0, 192.0))
    monkeypatch.setattr("kilndesigner.v2.reference_cohort.facts_for", _mixed_fuel_facts)
    assert _printed_fuel_kg("fake", False) == pytest.approx((2200.0, 3200.0))
    monkeypatch.setattr("kilndesigner.v2.reference_cohort.facts_for", _hr_facts)
    assert _printed_firing_hours("fake") == pytest.approx((12.0, 12.0))

    no_tgt = replace(load_spec(DEFAULT_DESIGN2_DIR / "kahler-salt.yaml"), firing=None)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("kilndesigner.v2.reference_cohort._target_info", _none_target)
        mp.setattr("kilndesigner.v2.reference_cohort.facts_for", _cone_facts)
        assert build_reference_profile(no_tgt).target_cone == "8"
    from kilndesigner.v2.heat.from_spec import ChamberGeometry

    assert _arch_rise_span_ratio(
        empty_spec,
        ChamberGeometry(
            "c",
            "circle",
            1.0,
            1.0,
            1.0,
            None,
            1.0,
            "dome",
            0.25,
            None,
            0.02,
            0.02,
            False,
            0.9,
            293.15,
            None,
        ),
    ) == pytest.approx(0.25)
    assert (
        _arch_rise_span_ratio(
            empty_spec,
            ChamberGeometry(
                "c",
                "rectangle",
                1.0,
                0.02,
                None,
                None,
                1.0,
                "vault",
                0.2,
                "across",
                0.02,
                0.02,
                False,
                0.9,
                293.15,
                None,
            ),
        )
        is None
    )

    # Empty spec with synthetic missing geometry inside evaluate_reference_cohort
    no_geom_rep = V2Report(
        id="no-geom", name="No Geom", mode="user", heat=V2HeatReport(kind="heat")
    )
    summary_empty = evaluate_reference_cohort(empty_spec, no_geom_rep)
    assert summary_empty.envelope_status == "interpolated"

    # Tiny <3 catalog skips optional metric bands cleanly
    monkeypatch.setattr(
        "kilndesigner.v2.reference_cohort.reference_catalog",
        lambda: (
            base_p,
            replace(
                base_p,
                kiln_id="ref-b",
                arch_rise_span_ratio=None,
                chimney_height_ratio=None,
                printed_firing_hours=None,
            ),
        ),
    )
    ols_spec = load_spec(DEFAULT_DESIGN2_DIR / "olsen-crossdraft-36.yaml")
    tiny_summary = evaluate_reference_cohort(
        ols_spec, design_spec(ols_spec, run_firing=False, resolve=True)
    )
    assert tiny_summary.metrics == ()


def test_kiln_spec_sanity_helper() -> None:
    assert KilnSpec is not None
