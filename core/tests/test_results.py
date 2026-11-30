"""Tests for v2 firing persistence and hybrid_types decoupling."""

from __future__ import annotations

import ast
import math
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from kilndesigner import hybrid, hybrid_types, plans
from kilndesigner.results import (
    V2_SERIES,
    V2_SUMMARY,
    V2FiringPoint,
    V2FiringSummary,
    read_v2_series,
    read_v2_summary,
    write_v2_firing,
)
from kilndesigner.v2.heat.firing import Firing
from kilndesigner.working import Finding, Step


def _make_firing(
    *,
    times: list[float],
    t_gases: list[list[float]],
    t_settings: list[list[float]],
    fuel_rate: list[float],
    air_share: list[float],
    lam: list[float] | None = None,
    energy: dict[str, float] | None = None,
    events: dict[tuple[int, float], float] | None = None,
    completed: bool = True,
    message: str = "",
    gas: tuple[str, ...] = ("chamber",),
    main: int = 0,
) -> Firing:
    return Firing(
        times=np.asarray(times, dtype=np.float64),
        t_gases=np.asarray(t_gases, dtype=np.float64),
        t_settings=np.asarray(t_settings, dtype=np.float64),
        fuel_rate=np.asarray(fuel_rate, dtype=np.float64),
        air_share=np.asarray(air_share, dtype=np.float64),
        energy=energy if energy is not None else {},
        events=events if events is not None else {},
        completed=completed,
        message=message,
        gas=gas,
        main=main,
        lam=np.zeros(0, dtype=np.float64) if lam is None else np.asarray(lam, dtype=np.float64),
    )


def test_hybrid_types_reexport_identity_and_frozen() -> None:
    assert hybrid.HybridAnalysis is hybrid_types.HybridAnalysis
    assert hybrid.CostPoint is hybrid_types.CostPoint

    pt = hybrid_types.CostPoint(
        temperature_f=1000.0,
        temperature_c=537.78,
        electric_per_kwh=0.12,
        propane_per_kwh=0.18,
        propane_reducing_per_kwh=None,
        element_surplus_kw=5.5,
    )
    analysis = hybrid_types.HybridAnalysis(
        element_power="11.5 kW",
        electric_ceiling="1050 °C",
        electric_ceiling_c=1050.0,
        cost_crossover=None,
        switch_over="900 °C",
        switch_over_c=900.0,
        switch_over_reason="reduction starts",
        points=[pt],
        working=[Step(name="Switch-over", value="900 °C")],
        findings=[Finding(level="info", message="ok")],
    )
    with pytest.raises(ValidationError):
        pt.electric_per_kwh = 0.2  # type: ignore[misc]
    with pytest.raises(ValidationError):
        analysis.switch_over_c = 800.0  # type: ignore[misc]
    assert hybrid_types.HybridAnalysis.model_validate_json(analysis.model_dump_json()) == analysis


def test_plans_does_not_import_hybrid() -> None:
    tree = ast.parse(Path(plans.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert "kilndesigner.hybrid_types" in imported
    assert "kilndesigner.hybrid" not in imported
    assert all(not mod.startswith("kilndesigner.hybrid.") for mod in imported)


def test_write_and_read_v2_firing_round_trip(tmp_path: Path) -> None:
    # main=1 selects the second gas column ("chamber"); t_settings[:, 0] selects setting 0
    firing = _make_firing(
        times=[0.0, 60.0, 120.0],
        t_gases=[[400.0, 300.0], [900.0, 750.0], [1400.0, 1300.0]],
        t_settings=[[295.0, 294.0], [700.0, 650.0], [1250.0, 1200.0]],
        fuel_rate=[0.01, 0.015, 0.02],
        air_share=[0.3, 0.5, 0.75],
        lam=[1.1, 1.05, 0.95],
        energy={"fuel kg": 1.8, "fuel heat": 8.0e7, "flue": 3.0e7},
        events={(1, 1200.0): 118.5, (0, 1273.15): 120.0},
        completed=True,
        message="the setting reached 1000 °C",
        gas=("firebox", "chamber"),
        main=1,
    )

    out_dir = tmp_path / "run_out"
    written = write_v2_firing(firing, out_dir, run_id="wood-1")
    assert {p.name for p in written} == {V2_SUMMARY, V2_SERIES}
    assert all(p.exists() for p in written)

    summary = read_v2_summary(out_dir)
    assert summary == V2FiringSummary(
        completed=True,
        message="the setting reached 1000 °C",
        duration_s=120.0,
        peak_gas_k=1300.0,
        peak_setting_k=1250.0,
        energy_j={"fuel kg": 1.8, "fuel heat": 8.0e7, "flue": 3.0e7},
        events={"0:1273.15": 120.0, "1:1200": 118.5},
        gas_names=["firebox", "chamber"],
        step_count=3,
    )

    series_pts = read_v2_series(out_dir)
    assert series_pts == [
        V2FiringPoint(
            time_s=0.0,
            t_gas_k=300.0,
            t_setting_k=295.0,
            fuel_rate_kg_s=0.01,
            air_share=0.3,
            lam=1.1,
        ),
        V2FiringPoint(
            time_s=60.0,
            t_gas_k=750.0,
            t_setting_k=700.0,
            fuel_rate_kg_s=0.015,
            air_share=0.5,
            lam=1.05,
        ),
        V2FiringPoint(
            time_s=120.0,
            t_gas_k=1300.0,
            t_setting_k=1250.0,
            fuel_rate_kg_s=0.02,
            air_share=0.75,
            lam=0.95,
        ),
    ]

    with pytest.raises(ValidationError):
        summary.completed = False  # type: ignore[misc]
    with pytest.raises(ValidationError):
        series_pts[0].time_s = 1.0  # type: ignore[misc]


def test_read_v2_series_downsamples_and_preserves_last_step(tmp_path: Path) -> None:
    n = 120
    times = [float(i * 10) for i in range(n)]
    firing = _make_firing(
        times=times,
        t_gases=[[300.0 + i] for i in range(n)],
        t_settings=[[295.0 + i] for i in range(n)],
        fuel_rate=[0.01] * n,
        air_share=[0.4] * n,
        lam=[1.05] * n,
    )
    write_v2_firing(firing, tmp_path)

    sampled = read_v2_series(tmp_path, max_points=15)
    assert len(sampled) <= 16
    assert sampled[0].time_s == 0.0
    assert sampled[-1].time_s == times[-1]
    assert sampled[-1].t_gas_k == 300.0 + (n - 1)
    assert [p.time_s for p in sampled] == sorted(p.time_s for p in sampled)

    full = read_v2_series(tmp_path, max_points=500)
    assert len(full) == n

    with pytest.raises(ValueError, match="max_points"):
        read_v2_series(tmp_path, max_points=0)


def test_write_v2_firing_handles_empty_times(tmp_path: Path) -> None:
    firing = Firing(
        times=np.zeros(0, dtype=np.float64),
        t_gases=np.zeros((0, 1), dtype=np.float64),
        t_settings=np.zeros((0, 0), dtype=np.float64),
        fuel_rate=np.zeros(0, dtype=np.float64),
        air_share=np.zeros(0, dtype=np.float64),
        energy={},
        events={},
        completed=False,
        message="aborted before start",
        gas=("chamber",),
    )
    write_v2_firing(firing, tmp_path)

    summary = read_v2_summary(tmp_path)
    assert summary.completed is False
    assert summary.message == "aborted before start"
    assert summary.duration_s == 0.0
    assert summary.peak_gas_k == 0.0
    assert summary.peak_setting_k == 0.0
    assert summary.step_count == 0
    assert read_v2_series(tmp_path) == []


def test_write_v2_firing_handles_empty_lam_empty_settings_and_nan_lam(tmp_path: Path) -> None:
    # Non-empty times with empty lam and zero-column t_settings/t_gases
    dir_empty = tmp_path / "empty_cols"
    firing_empty = Firing(
        times=np.array([0.0, 30.0]),
        t_gases=np.zeros((2, 0), dtype=np.float64),
        t_settings=np.zeros((2, 0), dtype=np.float64),
        fuel_rate=np.array([0.0, 5000.0]),
        air_share=np.array([0.1, 0.2]),
        energy={"fuel heat": 1.5e5},
        events={},
        completed=True,
        message="",
    )
    write_v2_firing(firing_empty, dir_empty)
    summary_empty = read_v2_summary(dir_empty)
    assert summary_empty.peak_gas_k == 0.0
    assert summary_empty.peak_setting_k == 0.0
    pts_empty = read_v2_series(dir_empty)
    assert pts_empty == [
        V2FiringPoint(
            time_s=0.0, t_gas_k=0.0, t_setting_k=0.0, fuel_rate_kg_s=0.0, air_share=0.1, lam=None
        ),
        V2FiringPoint(
            time_s=30.0,
            t_gas_k=0.0,
            t_setting_k=0.0,
            fuel_rate_kg_s=5000.0,
            air_share=0.2,
            lam=None,
        ),
    ]

    # Mixed NaN and finite values in lam
    dir_nan = tmp_path / "nan_lam"
    firing_nan = _make_firing(
        times=[0.0, 60.0, 120.0],
        t_gases=[[300.0], [500.0], [700.0]],
        t_settings=[[295.0], [450.0], [650.0]],
        fuel_rate=[1.0, 2.0, 3.0],
        air_share=[math.nan, 0.5, 0.6],
        lam=[math.nan, 1.15, math.nan],
    )
    write_v2_firing(firing_nan, dir_nan)
    pts_nan = read_v2_series(dir_nan)
    assert [p.lam for p in pts_nan] == [None, 1.15, None]
    assert math.isnan(pts_nan[0].air_share)
