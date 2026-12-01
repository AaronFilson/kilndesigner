"""Pure ``design2`` / ``v2.spec`` 52-kiln reference parity bar (ADR 0017 / ADR 0018)."""

from __future__ import annotations

import ast
import json
import math
from functools import cache
from pathlib import Path

import pytest
import yaml

from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat import gas
from kilndesigner.v2.heat.from_spec import draft_path_from_spec, target_from_spec
from kilndesigner.v2.heat.setting import load_from_spec
from kilndesigner.v2.report import (
    V2Report,
    design_spec,
    design_spec_with_firing,
    heat_report_from_spec,
)
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    KilnSpec,
    MissingField,
    load_spec,
    reference_specs,
)
from kilndesigner.v2.statics.from_spec import statics_band_from_spec, statics_from_spec
from kilndesigner.v2.statics.types import STATES, KilnStatics

EXPECTED_STATICS_PASS: frozenset[str] = frozenset(
    {
        "church-skaelskor",
        "fast-fire",
        "fast-fire-anderson",
        "hollyweird",
        "kahler-salt",
        "kato-coal",
        "olsen-crossdraft-36",
        "singh-coal",
    }
)

EXPECTED_DRAFT_PATH_PASS: frozenset[str] = frozenset(
    {
        "anagama-hole",
        "bidai",
        "bowen-mountain",
        "fast-fire",
        "hotchkiss-raw-clay",
        "kato-coal",
        "meaders-david",
        "miravet",
        "moveros-umbrella",
        "ninodaguia",
        "olsen-kit-16",
        "olsen-kit-50",
        "olsen-kit-100",
        "singh-coal",
        "singh-lowfire",
    }
)

HOT_DRAFT_TEMP_K = 1200.0
AMBIENT_TEMP_K = 293.15

BENCH_MATERIAL_MAP: dict[str, str] = {
    "dense firebrick, low and medium duty": "firebrick-medium-duty-smithfield",
    "medium-duty firebrick": "firebrick-medium-duty-smithfield",
    "intermediate-duty fire-clay brick": "firebrick-medium-duty-smithfield",
    "fire brick": "firebrick-medium-duty-smithfield",
    "brick": "building-brick-common",
    "bricks": "building-brick-common",
    "common building bricks used throughout Spain": "building-brick-common",
    "hard-burnt brick": "building-brick-common",
    "insulating brick": "ifb-k23",
    "castable": "kast-o-lite-26-li-plus",
}


@cache
def _wood_products() -> gas.Products:
    return gas.products(gas.wood(0.12, 19.0e6), 1.0, AMBIENT_TEMP_K)


@pytest.fixture(scope="module")
def ref_specs() -> dict[str, KilnSpec]:
    specs = reference_specs()
    assert len(specs) == 52
    return specs


def _assert_finite_numbers(numbers: dict[str, float], context: str) -> None:
    for key, value in numbers.items():
        assert math.isfinite(value), f"{context}: non-finite number {key}={value!r}"


def _assert_non_empty_missing(items: tuple[MissingField, ...], context: str) -> None:
    for item in items:
        assert item.path.strip(), f"{context}: empty MissingField.path"
        assert item.reason.strip(), f"{context}: empty MissingField.reason for {item.path!r}"


def _assert_draft_draws_positive_buoyancy(kid: str, path: dr.Path) -> None:
    wood = _wood_products()
    temps = dict.fromkeys(path.zones, HOT_DRAFT_TEMP_K)
    flow = dr.draw(path, temps, wood)
    assert math.isfinite(flow.air), f"{kid}: non-finite air={flow.air}"
    assert flow.air > 0.0, f"{kid}: air={flow.air}"
    assert math.isfinite(flow.gas), f"{kid}: non-finite gas={flow.gas}"
    assert flow.gas > 0.0, f"{kid}: gas={flow.gas}"
    np_z = dr.neutral_plane(path, temps, flow.air, wood)
    assert np_z is not None, f"{kid}: neutral_plane is None"
    assert math.isfinite(np_z), f"{kid}: neutral_plane={np_z!r}"


def test_reference_bar_has_zero_v1_imports_or_olsen_refs() -> None:
    source_path = Path(__file__)
    source = source_path.read_text(encoding="utf-8")
    tree = ast.parse(source)

    forbidden_prefixes = ("kilndesigner.model", "kilndesigner.designfile")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden_prefixes), (
                    f"forbidden v1 import {alias.name!r}"
                )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            assert not mod.startswith(forbidden_prefixes), f"forbidden v1 import {mod!r}"
            if mod == "kilndesigner":
                imported = {alias.name for alias in node.names}
                assert not (imported & {"model", "designfile"}), (
                    f"forbidden v1 import from kilndesigner: {imported}"
                )

    olsen_dir_posix = "/".join(("examples", "olsen"))
    olsen_dir_win = "\\".join(("examples", "olsen"))
    assert olsen_dir_posix not in source
    assert olsen_dir_win not in source


def test_fast_fire_pure_v2_parity_smoke() -> None:
    """Fast (< 5 s) single-kiln parity smoke across all pure ``v2.spec`` adapters."""
    spec = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")

    res = statics_from_spec(spec)
    assert isinstance(res, KilnStatics)
    assert res.missing is None
    assert res.stands == {"cold": True, "hot": True}
    assert res.all_stand is True
    _assert_finite_numbers(res.numbers, "fast-fire")

    band = statics_band_from_spec(spec)
    assert set(band) == {"lo", "point", "hi"}
    for corner, ks in band.items():
        assert ks.missing is None
        assert ks.stands == {"cold": True, "hot": True}
        assert ks.all_stand is True
        _assert_finite_numbers(ks.numbers, f"fast-fire[{corner}]")

    path = draft_path_from_spec(spec)
    assert len(path.elements) >= 1
    assert len(path.zones) >= 1
    _assert_draft_draws_positive_buoyancy("fast-fire", path)

    least = load_from_spec(spec, end="least")
    nominal = load_from_spec(spec, end="nominal")
    most = load_from_spec(spec, end="most")
    assert 0.0 < least.mass < nominal.mass < most.mass

    report = design_spec(spec)
    assert isinstance(report, V2Report)
    roundtrip = json.loads(json.dumps(report.to_dict()))
    assert roundtrip["id"] == "fast-fire"
    assert roundtrip["mode"] == "reference"


@pytest.mark.slow
def test_full_52_statics_and_band_parity_bar(ref_specs: dict[str, KilnSpec]) -> None:
    passed: set[str] = set()
    refused: set[str] = set()

    for kid, spec in sorted(ref_specs.items()):
        res = statics_from_spec(spec)
        assert isinstance(res, KilnStatics)
        assert set(res.stands) == set(STATES)

        band = statics_band_from_spec(spec)
        assert set(band) == {"lo", "point", "hi"}

        if res.all_stand is True:
            assert res.missing is None
            assert res.stands == {"cold": True, "hot": True}
            _assert_finite_numbers(res.numbers, kid)
            for corner, ks in band.items():
                assert ks.missing is None, f"{kid}[{corner}]: {ks.missing!r}"
                assert ks.stands == {"cold": True, "hot": True}
                assert ks.all_stand is True
                _assert_finite_numbers(ks.numbers, f"{kid}[{corner}]")
            passed.add(kid)
        else:
            assert res.all_stand is None, f"{kid}: unexpected failure {res.stands}"
            assert res.missing is not None
            assert res.missing.strip()
            for corner, ks in band.items():
                assert ks.all_stand is not False, f"{kid}[{corner}]: unexpected failure {ks.stands}"
            refused.add(kid)

    assert passed == EXPECTED_STATICS_PASS
    assert len(refused) == 52 - len(EXPECTED_STATICS_PASS)


@pytest.mark.slow
def test_full_52_draft_path_parity_bar(ref_specs: dict[str, KilnSpec]) -> None:
    passed: set[str] = set()
    refused: dict[str, str] = {}

    for kid, spec in sorted(ref_specs.items()):
        try:
            path = draft_path_from_spec(spec)
        except NotModelledError as exc:
            refused[kid] = str(exc)
        else:
            _assert_draft_draws_positive_buoyancy(kid, path)
            passed.add(kid)

    assert all(why.strip() for why in refused.values())
    assert passed == EXPECTED_DRAFT_PATH_PASS
    assert len(refused) == 52 - len(EXPECTED_DRAFT_PATH_PASS)


@pytest.mark.slow
def test_full_52_setting_load_parity_bar(ref_specs: dict[str, KilnSpec]) -> None:
    passed: set[str] = set()
    refused: dict[str, str] = {}

    for kid, spec in sorted(ref_specs.items()):
        try:
            least = load_from_spec(spec, end="least")
            nominal = load_from_spec(spec, end="nominal")
            most = load_from_spec(spec, end="most")
        except NotModelledError as exc:
            refused[kid] = str(exc)
        else:
            assert 0.0 < least.mass < nominal.mass < most.mass, (
                f"{kid}: {least.mass} < {nominal.mass} < {most.mass}"
            )
            for end_name, load in (("least", least), ("nominal", nominal), ("most", most)):
                dx = load.hi[0] - load.lo[0]
                dy = load.hi[1] - load.lo[1]
                dz = load.hi[2] - load.lo[2]
                assert dx > 0.0, f"{kid}[{end_name}]: dx={dx}"
                assert dy > 0.0, f"{kid}[{end_name}]: dy={dy}"
                assert dz > 0.0, f"{kid}[{end_name}]: dz={dz}"
                assert dx * dy * dz > 0.0
            passed.add(kid)

    assert all(why.strip() for why in refused.values())
    assert {"church-skaelskor", "fujiwara-bizen", "kannofen", "la-borne"} <= passed
    assert len(passed) >= 32
    assert len(passed) + len(refused) == 52


def test_benchmark_assumptions_unlock_statics_and_heat_report() -> None:
    bench_map = {
        "dense firebrick, low and medium duty": "firebrick-medium-duty-smithfield",
        "insulating brick": "ifb-k23",
        "common building bricks used throughout Spain": "building-brick-common",
    }
    for kid in ("bowen-mountain", "kaneko-car", "ninodaguia"):
        spec = load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml")
        strict = statics_from_spec(spec)
        assert strict.missing is not None
        bench = statics_from_spec(spec, material_map=bench_map)
        assert bench.missing is None, f"{kid}: {bench.missing}"
        assert bench.all_stand is True

    fast_fire = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    hr = heat_report_from_spec(fast_fire, wood=gas.wood(0.12, 19.0e6))
    assert not hr.missing
    assert hr.completed is True


@pytest.mark.slow
def test_full_52_design_spec_json_parity_bar(ref_specs: dict[str, KilnSpec]) -> None:
    for kid, spec in sorted(ref_specs.items()):
        report = design_spec(spec)
        assert isinstance(report, V2Report)
        _assert_non_empty_missing(report.missing, kid)
        if report.statics is not None:
            _assert_non_empty_missing(report.statics.missing, f"{kid}.statics")
        if report.heat is not None:
            _assert_non_empty_missing(report.heat.missing, f"{kid}.heat")

        payload = report.to_dict()
        roundtrip = json.loads(json.dumps(payload))
        assert roundtrip["id"] == kid
        assert roundtrip["mode"] == "reference"


@pytest.mark.slow
def test_all_33_user_examples_and_templates_zero_false_statics_failures() -> None:
    user_paths: list[Path] = []
    for path in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("mode") != "reference":
            user_paths.append(path)

    assert len(user_paths) == 33
    by_stem: dict[str, KilnStatics] = {}
    for path in user_paths:
        spec = load_spec(path)
        res = statics_from_spec(spec)
        assert res.all_stand is not False, f"{path.stem}: unexpected failure {res.stands}"
        by_stem[path.stem] = res

    dome_ex = by_stem["example-dome-castable-kiln"]
    assert dome_ex.stands == {"cold": True, "hot": True}
    assert dome_ex.all_stand is True


@pytest.mark.slow
def test_full_52_benchmark_statics_zero_false_failures(ref_specs: dict[str, KilnSpec]) -> None:
    passed: set[str] = set()

    for kid, spec in sorted(ref_specs.items()):
        res = statics_from_spec(spec, material_map=BENCH_MATERIAL_MAP)
        assert res.all_stand is not False, f"{kid}: unexpected failure {res.stands}"
        if res.all_stand is True:
            assert res.missing is None
            assert res.stands == {"cold": True, "hot": True}
            _assert_finite_numbers(res.numbers, f"{kid}[bench]")
            passed.add(kid)

        band = statics_band_from_spec(spec, material_map=BENCH_MATERIAL_MAP)
        assert set(band) == {"lo", "point", "hi"}
        for corner, ks in band.items():
            assert ks.all_stand is not False, f"{kid}[{corner}]: unexpected failure {ks.stands}"

    assert len(passed) >= 11


@pytest.mark.slow
def test_reference_kiln_transient_firing_and_hot_statics_bridge() -> None:
    spec = load_spec(DEFAULT_DESIGN2_DIR / "olsen-crossdraft-36.yaml")
    report, firing = design_spec_with_firing(
        spec,
        run_firing=True,
        wood=gas.propane(),
        firing_mode=fi.FixedInput(0.008),
        firing_limit_s=8 * 3600.0,
        n_rays=500,
    )
    assert firing is not None
    assert firing.completed is True
    assert firing.t_setting.max() >= target_from_spec(spec)
    fuel_heat = float(firing.energy["fuel heat"])
    assert math.isfinite(fuel_heat)
    assert fuel_heat > 0.0
    assert report.statics is not None
    assert report.statics.stands == {"cold": True, "hot": True}
    assert report.statics.all_stand is True
