"""A simulated v2 firing on disk: Parquet files, read back with DuckDB (ADR 0007).

A run's folder holds:

- ``v2_firing.json``: the summary (:class:`V2FiringSummary`);
- ``v2_series.parquet``: the firing at every output step (time, temperatures, fuel rate, air).

The CLI, the API and a notebook read the same files. Queries downsample to what a chart can show.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from kilndesigner.v2.heat.firing import Firing

V2_SUMMARY = "v2_firing.json"
V2_SERIES = "v2_series.parquet"


def _query(sql: str, params: list[object]) -> list[tuple[Any, ...]]:
    with duckdb.connect() as con:
        return con.execute(sql, params).fetchall()


class V2FiringPoint(BaseModel):
    """A v2 firing's state at one output time."""

    model_config = ConfigDict(frozen=True)

    time_s: float
    t_gas_k: float
    t_setting_k: float
    fuel_rate_kg_s: float
    air_share: float
    lam: float | None = None


class V2FiringSummary(BaseModel):
    """The persisted summary of one v2 firing."""

    model_config = ConfigDict(frozen=True)

    completed: bool
    message: str
    duration_s: float
    peak_gas_k: float
    peak_setting_k: float
    energy_j: dict[str, float]
    events: dict[str, float]
    gas_names: list[str]
    step_count: int


_V2_SERIES_SCHEMA = pa.schema(
    [
        ("time_s", pa.float64()),
        ("t_gas_k", pa.float64()),
        ("t_setting_k", pa.float64()),
        ("fuel_rate_kg_s", pa.float64()),
        ("air_share", pa.float64()),
        ("lam", pa.float64()),
    ]
)


def write_v2_firing(firing: Firing, folder: Path, run_id: str = "run") -> list[Path]:
    """Write a v2 firing's summary JSON and time-series Parquet into ``folder``."""
    del run_id
    folder.mkdir(parents=True, exist_ok=True)
    n = len(firing.times)
    has_gas = n > 0 and firing.t_gases.size > 0
    has_setting = n > 0 and firing.t_settings.size > 0
    t_gas_list = [float(x) for x in firing.t_gas] if has_gas else [0.0] * n
    t_setting_list = [float(x) for x in firing.t_settings[:, 0]] if has_setting else [0.0] * n
    if len(firing.lam) == 0:
        lam_list: list[float | None] = [None] * n
    else:
        lam_list = [None if math.isnan(float(x)) else float(x) for x in firing.lam]

    table = pa.table(
        {
            "time_s": [float(x) for x in firing.times],
            "t_gas_k": t_gas_list,
            "t_setting_k": t_setting_list,
            "fuel_rate_kg_s": [float(x) for x in firing.fuel_rate],
            "air_share": [float(x) for x in firing.air_share],
            "lam": lam_list,
        },
        schema=_V2_SERIES_SCHEMA,
    )
    series_path = folder / V2_SERIES
    pq.write_table(table, series_path)

    summary = V2FiringSummary(
        completed=bool(firing.completed),
        message=str(firing.message),
        duration_s=float(firing.times[-1]) if n > 0 else 0.0,
        peak_gas_k=max(t_gas_list) if has_gas else 0.0,
        peak_setting_k=max(t_setting_list) if has_setting else 0.0,
        energy_j={str(k): float(v) for k, v in firing.energy.items()},
        events={
            f"{setting}:{temp_k:g}": float(when_s)
            for (setting, temp_k), when_s in sorted(firing.events.items())
        },
        gas_names=[str(g) for g in firing.gas],
        step_count=n,
    )
    summary_path = folder / V2_SUMMARY
    summary_path.write_text(summary.model_dump_json(), encoding="utf-8")
    return [summary_path, series_path]


def read_v2_summary(folder: Path) -> V2FiringSummary:
    """Read the persisted v2 firing summary from ``folder``."""
    return V2FiringSummary.model_validate_json((folder / V2_SUMMARY).read_bytes())


def read_v2_series(folder: Path, max_points: int = 500) -> list[V2FiringPoint]:
    """The v2 firing's series, every n-th step so that at most ``max_points`` come back (the
    last step always among them)."""
    if max_points < 1:
        raise ValueError("max_points must be at least 1")
    path = (folder / V2_SERIES).as_posix()
    rows = _query(
        """
        WITH s AS (SELECT *, row_number() OVER () - 1 AS i, count(*) OVER () AS n
                   FROM read_parquet(?))
        SELECT * EXCLUDE (i, n) FROM s
        WHERE i % greatest(1, ceil(n / ?::DOUBLE)::BIGINT) = 0 OR i = n - 1
        ORDER BY i
        """,
        [path, max_points],
    )
    names = list(V2FiringPoint.model_fields)
    return [V2FiringPoint(**dict(zip(names, r, strict=True))) for r in rows]


def summarize_v2_firing_in_memory(
    firing: Firing, max_points: int = 240
) -> tuple[V2FiringSummary, list[V2FiringPoint]]:
    """Build a ``V2FiringSummary`` and downsampled ``V2FiringPoint`` list directly in memory."""
    if max_points < 1:
        raise ValueError("max_points must be at least 1")
    n = len(firing.times)
    has_gas = n > 0 and firing.t_gases.size > 0
    has_setting = n > 0 and firing.t_settings.size > 0
    t_gas_list = [float(x) for x in firing.t_gas] if has_gas else [0.0] * n
    t_setting_list = [float(x) for x in firing.t_settings[:, 0]] if has_setting else [0.0] * n
    if len(firing.lam) == 0:
        lam_list: list[float | None] = [None] * n
    else:
        lam_list = [None if math.isnan(float(x)) else float(x) for x in firing.lam]

    summary = V2FiringSummary(
        completed=bool(firing.completed),
        message=str(firing.message),
        duration_s=float(firing.times[-1]) if n > 0 else 0.0,
        peak_gas_k=max(t_gas_list) if has_gas else 0.0,
        peak_setting_k=max(t_setting_list) if has_setting else 0.0,
        energy_j={str(k): float(v) for k, v in firing.energy.items()},
        events={
            f"{setting}:{temp_k:g}": float(when_s)
            for (setting, temp_k), when_s in sorted(firing.events.items())
        },
        gas_names=[str(g) for g in firing.gas],
        step_count=n,
    )

    if n == 0:
        return summary, []
    stride = max(1, math.ceil(n / max_points))
    indices = [i for i in range(n) if i % stride == 0 or i == n - 1]
    points = [
        V2FiringPoint(
            time_s=float(firing.times[i]),
            t_gas_k=t_gas_list[i],
            t_setting_k=t_setting_list[i],
            fuel_rate_kg_s=float(firing.fuel_rate[i]),
            air_share=float(firing.air_share[i]),
            lam=lam_list[i],
        )
        for i in indices
    ]
    return summary, points
