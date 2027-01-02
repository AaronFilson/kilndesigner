"""Controller firing-log ingestion, comparison, and bounded parameter calibration (M9).

Parses real ceramic kiln controller logs from ``jbruce12000/kiln-controller`` (JSON/CSV),
Bartlett ``Genesis`` CSV, and Skutt ``KilnLink`` / generic ``time,temperature`` CSV into
validated SI arrays, then compares and optionally calibrates a physics-seeded transient
2-node chamber/wall thermal model derived directly from ``KilnSpec``.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import least_squares

from kilndesigner.thermal.surface import Orientation, StillAirSurface
from kilndesigner.thermal.transient import Layer
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat.from_spec import (
    ChamberGeometry,
    ambient_from_spec,
    geometry_summary_from_spec,
    layer_from_spec,
    shell_emissivity_from_spec,
)
from kilndesigner.v2.heat.walls import linear_area
from kilndesigner.v2.spec import KilnSpec, LiningSpec
from kilndesigner.working import Step

type LogFormatName = Literal[
    "kiln_controller_json",
    "kiln_controller_csv",
    "bartlett_genesis_csv",
    "kilnlink_csv",
]
type LogFormatHint = Literal[
    "auto",
    "kiln_controller_json",
    "kiln_controller_csv",
    "bartlett_genesis_csv",
    "kilnlink_csv",
]
type TempUnit = Literal["C", "F", "K"]
type TimeUnit = Literal["s", "min", "hr"]

MIN_POINTS = 3
MIN_TEMP_K = 200.0
MAX_TEMP_K = 2200.0
DEFAULT_MAX_TRACE_POINTS = 160
CONDUCTIVITY_SCALE_BOUNDS: tuple[float, float] = (0.6, 1.6)
LOSS_SCALE_BOUNDS: tuple[float, float] = (0.6, 1.8)

_VALID_FORMAT_HINTS = frozenset(
    {
        "auto",
        "kiln_controller_json",
        "kiln_controller_csv",
        "bartlett_genesis_csv",
        "kilnlink_csv",
    }
)
_HHMMSS_RE = re.compile(r"^(\d+):([0-5]?\d)(?::([0-5]?\d(?:\.\d+)?))?$")
_TIME_UNIT_RE = re.compile(
    r"^([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*(s|sec|secs|seconds?|m|min|mins|minutes?|h|hr|hrs|hours?)$",
    re.IGNORECASE,
)
_TC_COL_RE = re.compile(r"^tc\s*\d+\b", re.IGNORECASE)
_F_UNIT_WORDS = frozenset({"f", "degf", "fahrenheit"})
_C_UNIT_WORDS = frozenset({"c", "degc", "celsius"})
_K_UNIT_WORDS = frozenset({"k", "kelvin"})
_AIR_RHO_KG_M3 = 1.2
_GAS_CP_J_KG_K = 1100.0
_WARE_DENSITY_KG_M3 = 160.0
_WARE_CP_J_KG_K = 1000.0
_DEFAULT_POWER_DENSITY_W_M3 = 45_000.0  # baseline net thermal power density for unrated wood kilns
_PARASITIC_LOSS_FRACTION = 0.25  # baseline flue/opening/infiltration loss share relative to wall U
_OIL_DENSITY_KG_M3 = 840.0


@dataclass(frozen=True)
class ParsedFiringLog:
    """Validated firing-log time series in SI units (seconds, Kelvin, 0..1 duty)."""

    format_name: LogFormatName
    time_s: tuple[float, ...]
    temp_k: tuple[float, ...]
    setpoint_k: tuple[float | None, ...]
    duty_fraction: tuple[float | None, ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class FiringLogTracePoint:
    """One downsampled comparison point in display-friendly Celsius and hours."""

    time_hr: float
    measured_c: float
    predicted_c: float
    calibrated_c: float

    def to_dict(self) -> dict[str, float]:
        """Serialize this trace point to a JSON-compatible dictionary."""
        return {
            "time_hr": self.time_hr,
            "measured_c": self.measured_c,
            "predicted_c": self.predicted_c,
            "calibrated_c": self.calibrated_c,
        }


@dataclass(frozen=True)
class FiringLogComparison:
    """Comparison and optional calibration summary of a firing log against a ``KilnSpec``."""

    format_name: str
    point_count: int
    duration_hours: float
    rmse_k: float
    rmse_f: float
    max_abs_error_k: float
    measured_peak_c: float
    predicted_peak_c: float
    ramp_rate_mae_c_hr: float
    calibrated: bool
    conductivity_scale: float
    loss_scale: float
    calibrated_rmse_k: float
    calibrated_rmse_f: float
    warnings: tuple[str, ...]
    trace: tuple[FiringLogTracePoint, ...]
    steps: tuple[Step, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize this firing-log comparison to a JSON-compatible dictionary."""
        return {
            "format_name": self.format_name,
            "point_count": self.point_count,
            "duration_hours": self.duration_hours,
            "rmse_k": self.rmse_k,
            "rmse_f": self.rmse_f,
            "max_abs_error_k": self.max_abs_error_k,
            "measured_peak_c": self.measured_peak_c,
            "predicted_peak_c": self.predicted_peak_c,
            "ramp_rate_mae_c_hr": self.ramp_rate_mae_c_hr,
            "calibrated": self.calibrated,
            "conductivity_scale": self.conductivity_scale,
            "loss_scale": self.loss_scale,
            "calibrated_rmse_k": self.calibrated_rmse_k,
            "calibrated_rmse_f": self.calibrated_rmse_f,
            "warnings": list(self.warnings),
            "trace": [pt.to_dict() for pt in self.trace],
            "steps": [step.model_dump() for step in self.steps],
        }


@dataclass(frozen=True)
class _ThermalModelParams:
    chamber_name: str
    volume_m3: float
    area_in_m2: float
    ambient_k: float
    c_chamber_j_k: float
    c_wall_j_k: float
    r_cw_k_w: float
    r_wo_wall_k_w: float
    r_wo_out_k_w: float
    g_loss_w_k: float
    rated_power_w: float
    rated_power_source: str
    steady_wall_loss_w: float
    peak_ref_k: float
    layer_summary: str


def _clean_header(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip().lstrip("\ufeff").lower())


def _parse_float(raw: Any, label: str) -> float:
    if isinstance(raw, bool):
        raise ValueError(f"{label}: expected a number, got boolean {raw!r}")
    if isinstance(raw, int | float):
        val = float(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            raise ValueError(f"{label}: empty numeric value")
        try:
            val = float(text)
        except ValueError as exc:
            raise ValueError(f"{label}: invalid numeric value {raw!r}") from exc
    else:
        raise ValueError(f"{label}: unsupported value {raw!r}")
    if not math.isfinite(val):
        raise ValueError(f"{label}: non-finite value {raw!r}")
    return val


def _parse_optional_float(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        val = float(raw)
        return val if math.isfinite(val) else None
    text = str(raw).strip()
    if not text or text.lower() in {"nan", "none", "null", "n/a", "-"}:
        return None
    try:
        val = float(text)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _parse_time_seconds(raw: Any, default_unit: TimeUnit = "s") -> float:
    if isinstance(raw, bool):
        raise ValueError(f"time: expected a number or timestamp, got boolean {raw!r}")
    scale = {"s": 1.0, "min": 60.0, "hr": 3600.0}[default_unit]
    if isinstance(raw, int | float):
        val = float(raw) * scale
        if not math.isfinite(val) or val < 0.0:
            raise ValueError(f"invalid elapsed time {raw!r}: must be finite and non-negative")
        return val
    text = str(raw).strip()
    if not text:
        raise ValueError("empty timestamp")
    hhmm = _HHMMSS_RE.match(text)
    if hhmm:
        hours = int(hhmm.group(1))
        minutes = int(hhmm.group(2))
        seconds = float(hhmm.group(3)) if hhmm.group(3) is not None else 0.0
        return hours * 3600.0 + minutes * 60.0 + seconds
    suffixed = _TIME_UNIT_RE.match(text)
    if suffixed:
        num = float(suffixed.group(1))
        unit_tok = suffixed.group(2).lower()
        if unit_tok.startswith("h"):
            factor = 3600.0
        elif unit_tok.startswith("m"):
            factor = 60.0
        else:
            factor = 1.0
        val = num * factor
        if not math.isfinite(val) or val < 0.0:
            raise ValueError(f"invalid elapsed time {raw!r}: must be finite and non-negative")
        return val
    val = _parse_float(text, "time") * scale
    if val < 0.0:
        raise ValueError(f"invalid elapsed time {raw!r}: must be finite and non-negative")
    return val


def _parse_duty(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        val = float(raw)
        had_percent = False
    else:
        text = str(raw).strip()
        if not text:
            return None
        had_percent = text.endswith("%")
        cleaned = text[:-1].strip() if had_percent else text
        parsed = _parse_optional_float(cleaned)
        if parsed is None:
            return None
        val = parsed
    if not math.isfinite(val):
        return None
    if had_percent or val > 1.0 + 1e-9:
        val /= 100.0
    if val < -1e-6 or val > 1.0 + 1e-6:
        raise ValueError(f"duty fraction out of range [0, 1] (or 0..100%): {raw!r}")
    return min(1.0, max(0.0, val))


def _explicit_temp_unit(raw: Any) -> TempUnit | None:
    if raw is None:
        return None
    cleaned = re.sub(r"[°\s()\[\]_/-]+", "", str(raw).strip().lower())
    if cleaned in _F_UNIT_WORDS:
        return "F"
    if cleaned in _C_UNIT_WORDS:
        return "C"
    if cleaned in _K_UNIT_WORDS:
        return "K"
    return None


def _header_temp_unit(header: str) -> TempUnit | None:
    if re.search(r"(?:°\s*f|\bdeg\s*f\b|\(\s*f\s*\)|_f$|fahrenheit)", header):
        return "F"
    if re.search(r"(?:°\s*c|\bdeg\s*c\b|\(\s*c\s*\)|_c$|celsius)", header):
        return "C"
    if re.search(r"(?:\bdeg\s*k\b|\(\s*k\s*\)|_k$|kelvin)", header):
        return "K"
    return None


def _header_time_unit(header: str) -> TimeUnit:
    if re.search(r"(?:\bhr\b|\bhrs\b|\bhours?\b|\(\s*h\s*\))", header):
        return "hr"
    if re.search(r"(?:\bmin\b|\bmins\b|\bminutes?\b|\(\s*m\s*\))", header):
        return "min"
    return "s"


def _resolve_temp_unit(explicit: TempUnit | None, raw_temps: Sequence[float]) -> TempUnit:
    if explicit is not None:
        return explicit
    return "F" if raw_temps and max(raw_temps) > 1450.0 else "C"


def _to_kelvin(value: float, unit: TempUnit) -> float:
    if unit == "F":
        return (value - 32.0) * 5.0 / 9.0 + 273.15
    if unit == "K":
        return value
    return value + 273.15


def _pick_key(mapping: Mapping[str, Any], candidates: Sequence[str]) -> str | None:
    lower_map = {_clean_header(k): k for k in mapping}
    for cand in candidates:
        if cand in lower_map:
            return lower_map[cand]
    return None


def _extract_json_samples(
    payload: Any,
) -> tuple[list[tuple[float, float, float | None, float | None]], TempUnit | None, list[str]]:
    explicit_unit: TempUnit | None = None
    warnings: list[str] = []
    source: Any = payload

    if isinstance(payload, dict):
        for key in ("scale", "unit", "temp_scale", "temp_unit", "units"):
            if key in payload:
                maybe_unit = _explicit_temp_unit(payload[key])
                if maybe_unit is not None:
                    explicit_unit = maybe_unit
                    break
        for container_key in ("log", "temps", "data", "samples"):
            if container_key in payload:
                source = payload[container_key]
                break

    rows: list[tuple[float, float, float | None, float | None]] = []

    if isinstance(source, dict):
        # Columnar format: {"time": [...], "temperature": [...], ...}
        t_key = _pick_key(source, ("time", "elapsed", "runtime", "t", "seconds"))
        y_key = _pick_key(source, ("temperature", "temp", "pv", "tc1", "tc 1"))
        if (
            t_key is not None
            and y_key is not None
            and isinstance(source[t_key], list)
            and isinstance(source[y_key], list)
        ):
            times_list: list[Any] = source[t_key]
            temps_list: list[Any] = source[y_key]
            sp_key = _pick_key(source, ("target", "setpoint", "set_point", "set point", "sp"))
            du_key = _pick_key(source, ("heat", "duty", "output", "duty_fraction", "pct_output"))
            sp_list = (
                source[sp_key] if sp_key is not None and isinstance(source[sp_key], list) else None
            )
            du_list = (
                source[du_key] if du_key is not None and isinstance(source[du_key], list) else None
            )
            if len(times_list) != len(temps_list):
                raise ValueError(
                    f"JSON columnar arrays have mismatched lengths: "
                    f"{len(times_list)} vs {len(temps_list)}"
                )
            for idx, (rt, ry) in enumerate(zip(times_list, temps_list, strict=True)):
                t_s = _parse_time_seconds(rt)
                temp_v = _parse_float(ry, f"sample[{idx}].temperature")
                sp_v = (
                    _parse_optional_float(sp_list[idx])
                    if sp_list is not None and idx < len(sp_list)
                    else None
                )
                du_v = (
                    _parse_duty(du_list[idx])
                    if du_list is not None and idx < len(du_list)
                    else None
                )
                rows.append((t_s, temp_v, sp_v, du_v))
            return rows, explicit_unit, warnings

        # Timestamp-keyed mapping: {"0": {"temperature": ...}, ...}
        item_iter: list[tuple[Any, Any]] = list(source.items())
        for idx, (k, item) in enumerate(item_iter):
            if not isinstance(item, dict):
                raise ValueError(f"JSON sample {k!r}: expected object or list of objects")
            tk = _pick_key(item, ("time", "elapsed", "runtime", "t", "seconds"))
            yk = _pick_key(item, ("temperature", "temp", "pv", "tc1", "tc 1"))
            if yk is None:
                raise ValueError(f"JSON sample[{idx}]: missing temperature field")
            t_s = _parse_time_seconds(item[tk] if tk is not None else k)
            temp_v = _parse_float(item[yk], f"sample[{idx}].temperature")
            spk = _pick_key(item, ("target", "setpoint", "set_point", "set point", "sp"))
            duk = _pick_key(item, ("heat", "duty", "output", "duty_fraction", "pct_output"))
            sp_v = _parse_optional_float(item[spk]) if spk is not None else None
            du_v = _parse_duty(item[duk]) if duk is not None else None
            if explicit_unit is None:
                uk = _pick_key(item, ("scale", "unit", "temp_scale", "temp_unit"))
                if uk is not None:
                    explicit_unit = _explicit_temp_unit(item[uk])
            rows.append((t_s, temp_v, sp_v, du_v))
        return rows, explicit_unit, warnings

    if isinstance(source, list):
        for idx, item in enumerate(source):
            if not isinstance(item, dict):
                raise ValueError(f"JSON sample[{idx}]: expected object")
            tk = _pick_key(item, ("time", "elapsed", "runtime", "t", "seconds"))
            yk = _pick_key(item, ("temperature", "temp", "pv", "tc1", "tc 1"))
            if tk is None or yk is None:
                raise ValueError(f"JSON sample[{idx}]: missing time or temperature field")
            t_s = _parse_time_seconds(item[tk])
            temp_v = _parse_float(item[yk], f"sample[{idx}].temperature")
            spk = _pick_key(item, ("target", "setpoint", "set_point", "set point", "sp"))
            duk = _pick_key(item, ("heat", "duty", "output", "duty_fraction", "pct_output"))
            sp_v = _parse_optional_float(item[spk]) if spk is not None else None
            du_v = _parse_duty(item[duk]) if duk is not None else None
            if explicit_unit is None:
                uk = _pick_key(item, ("scale", "unit", "temp_scale", "temp_unit"))
                if uk is not None:
                    explicit_unit = _explicit_temp_unit(item[uk])
            rows.append((t_s, temp_v, sp_v, du_v))
        return rows, explicit_unit, warnings

    raise ValueError("JSON firing log must contain a list or mapping of samples")


def _find_csv_header(raw_lines: list[str]) -> tuple[int, list[str]]:
    for idx, line in enumerate(raw_lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parsed = next(csv.reader([stripped]))
        headers = [_clean_header(col) for col in parsed]
        if len(headers) < 2:
            continue
        has_time = any(
            any(tok in h for tok in ("time", "elapsed", "runtime", "timestamp", "minutes", "hours"))
            for h in headers
        )
        has_temp = any(
            _TC_COL_RE.match(h) or any(tok in h for tok in ("temp", "temperature", "pv", "zone"))
            for h in headers
        )
        if has_time and has_temp:
            return idx, headers
    raise ValueError("could not locate CSV header row with time and temperature columns")


def _detect_format(raw_text: str) -> LogFormatName:
    stripped = raw_text.lstrip("\ufeff").strip()
    if stripped.startswith(("{", "[")):
        return "kiln_controller_json"
    lines = stripped.splitlines()
    try:
        _, headers = _find_csv_header(lines)
    except ValueError:
        return "kilnlink_csv"
    joined = " | ".join(headers)
    if any(_TC_COL_RE.match(h) for h in headers) or "set point" in joined or "% output" in joined:
        return "bartlett_genesis_csv"
    if "heat" in headers or ("runtime" in joined and "target" in joined):
        return "kiln_controller_csv"
    return "kilnlink_csv"


def _parse_csv_rows(
    raw_text: str,
) -> tuple[list[tuple[float, float, float | None, float | None]], TempUnit | None, list[str]]:
    lines = raw_text.lstrip("\ufeff").splitlines()
    header_idx, headers = _find_csv_header(lines)
    warnings: list[str] = []

    time_idx = next(
        (
            i
            for i, h in enumerate(headers)
            if any(
                tok in h for tok in ("elapsed", "runtime", "time", "timestamp", "minutes", "hours")
            )
        ),
        0,
    )
    time_unit = _header_time_unit(headers[time_idx])

    tc_indices = [i for i, h in enumerate(headers) if _TC_COL_RE.match(h)]
    if tc_indices:
        temp_indices = tc_indices
    else:
        temp_idx = next(
            (
                i
                for i, h in enumerate(headers)
                if any(tok in h for tok in ("temperature", "temp", "pv", "zone"))
            ),
            -1,
        )
        if temp_idx < 0:
            raise ValueError("CSV header missing temperature column")
        temp_indices = [temp_idx]

    sp_idx = next(
        (
            i
            for i, h in enumerate(headers)
            if any(tok in h for tok in ("set point", "setpoint", "set_point", "target", "sp"))
        ),
        None,
    )
    duty_idx = next(
        (
            i
            for i, h in enumerate(headers)
            if any(tok in h for tok in ("% output", "output", "duty", "heat"))
        ),
        None,
    )

    explicit_unit: TempUnit | None = None
    for ti in temp_indices:
        explicit_unit = _header_temp_unit(headers[ti])
        if explicit_unit is not None:
            break

    reader = csv.reader(io.StringIO("\n".join(lines[header_idx + 1 :])))
    rows: list[tuple[float, float, float | None, float | None]] = []
    skipped_bad = 0
    for row in reader:
        if not row or all(not cell.strip() for cell in row):
            continue
        if len(row) <= max(time_idx, *temp_indices):
            skipped_bad += 1
            continue
        t_s = _parse_time_seconds(row[time_idx], default_unit=time_unit)
        tc_vals = [_parse_optional_float(row[i]) for i in temp_indices]
        valid_tcs = [v for v in tc_vals if v is not None]
        if not valid_tcs:
            skipped_bad += 1
            continue
        temp_v = sum(valid_tcs) / len(valid_tcs)
        sp_v = (
            _parse_optional_float(row[sp_idx]) if sp_idx is not None and sp_idx < len(row) else None
        )
        du_v = _parse_duty(row[duty_idx]) if duty_idx is not None and duty_idx < len(row) else None
        rows.append((t_s, temp_v, sp_v, du_v))

    if skipped_bad > 0:
        warnings.append(f"Skipped {skipped_bad} incomplete CSV row(s)")
    return rows, explicit_unit, warnings


def _mean_optional(values: Sequence[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return sum(present) / len(present) if present else None


def _finalize_parsed_log(
    format_name: LogFormatName,
    rows: list[tuple[float, float, float | None, float | None]],
    explicit_unit: TempUnit | None,
    warnings: list[str],
) -> ParsedFiringLog:
    if len(rows) < MIN_POINTS:
        raise ValueError(f"firing log requires at least {MIN_POINTS} valid points, got {len(rows)}")
    raw_temps = [r[1] for r in rows]
    temp_unit = _resolve_temp_unit(explicit_unit, raw_temps)

    # Convert temperatures to Kelvin and validate ADR 0009 physical bounds
    converted: list[tuple[float, float, float | None, float | None]] = []
    for t_s, temp_raw, sp_raw, du in rows:
        t_k = _to_kelvin(temp_raw, temp_unit)
        if not (MIN_TEMP_K <= t_k <= MAX_TEMP_K):
            raise ValueError(
                f"temperature {temp_raw:g} °{temp_unit} ({t_k:.1f} K) outside valid range "
                f"[{MIN_TEMP_K:.0f}, {MAX_TEMP_K:.0f}] K"
            )
        sp_k = _to_kelvin(sp_raw, temp_unit) if sp_raw is not None else None
        if sp_k is not None and not (MIN_TEMP_K <= sp_k <= MAX_TEMP_K):
            raise ValueError(
                f"setpoint {sp_raw:g} °{temp_unit} ({sp_k:.1f} K) outside valid range "
                f"[{MIN_TEMP_K:.0f}, {MAX_TEMP_K:.0f}] K"
            )
        converted.append((t_s, t_k, sp_k, du))

    # Sort if out of order
    out_of_order = any(converted[i][0] < converted[i - 1][0] for i in range(1, len(converted)))
    if out_of_order:
        converted.sort(key=lambda item: item[0])
        warnings.append("Sorted out-of-order timestamps")

    # Deduplicate identical timestamps by averaging values
    deduped: list[tuple[float, float, float | None, float | None]] = []
    dup_count = 0
    i = 0
    while i < len(converted):
        j = i + 1
        while j < len(converted) and math.isclose(
            converted[j][0], converted[i][0], rel_tol=0.0, abs_tol=1e-9
        ):
            j += 1
        if j - i > 1:
            dup_count += j - i - 1
            grp = converted[i:j]
            deduped.append(
                (
                    grp[0][0],
                    sum(g[1] for g in grp) / len(grp),
                    _mean_optional([g[2] for g in grp]),
                    _mean_optional([g[3] for g in grp]),
                )
            )
        else:
            deduped.append(converted[i])
        i = j

    if dup_count > 0:
        warnings.append(f"Deduplicated {dup_count} duplicate timestamp(s)")

    if len(deduped) < MIN_POINTS:
        raise ValueError(
            f"firing log requires at least {MIN_POINTS} unique timestamps, got {len(deduped)}"
        )

    return ParsedFiringLog(
        format_name=format_name,
        time_s=tuple(r[0] for r in deduped),
        temp_k=tuple(r[1] for r in deduped),
        setpoint_k=tuple(r[2] for r in deduped),
        duty_fraction=tuple(r[3] for r in deduped),
        warnings=tuple(warnings),
    )


def parse_firing_log(
    raw_text: str,
    format_hint: LogFormatHint = "auto",
) -> ParsedFiringLog:
    """Parse a firing log text blob into validated SI arrays.

    Supports ``jbruce12000/kiln-controller`` JSON and CSV, Bartlett ``Genesis`` CSV, and Skutt
    ``KilnLink`` / generic ``time,temperature`` CSV. Raises ``ValueError`` on empty input,
    fewer than 3 unique points, unparseable timestamps, or out-of-range temperatures.
    """
    if format_hint not in _VALID_FORMAT_HINTS:
        raise ValueError(f"unsupported format_hint: {format_hint!r}")
    if not raw_text or not raw_text.strip():
        raise ValueError("firing log is empty")

    chosen: LogFormatName = _detect_format(raw_text) if format_hint == "auto" else format_hint

    if chosen == "kiln_controller_json":
        try:
            payload = json.loads(raw_text.lstrip("\ufeff"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON firing log: {exc}") from exc
        rows, explicit_unit, warnings = _extract_json_samples(payload)
    else:
        rows, explicit_unit, warnings = _parse_csv_rows(raw_text)

    return _finalize_parsed_log(chosen, rows, explicit_unit, warnings)


def _try_resolve_layers(lining: LiningSpec | None, spec: KilnSpec) -> tuple[Layer, ...]:
    if lining is None or not lining.layers:
        return ()
    layers: list[Layer] = []
    for layer_spec in lining.layers:
        try:
            layers.append(layer_from_spec(layer_spec, spec=spec))
        except NotModelledError:
            continue
    return tuple(layers)


def _section_areas(geom: ChamberGeometry) -> tuple[float, float, float]:
    """Return ``(floor_area, walls_area, roof_area)`` in m² for a ``ChamberGeometry``."""
    a_floor = geom.floor_area
    if geom.plan == "rectangle":
        a_walls = 2.0 * (geom.length + geom.width) * geom.height
        if geom.roof_form == "vault" and geom.roof_rise > 0.0:
            span = geom.width if (geom.roof_spans or "across") == "across" else geom.length
            run = geom.length if (geom.roof_spans or "across") == "across" else geom.width
            r = (span * span / 4.0 + geom.roof_rise * geom.roof_rise) / (2.0 * geom.roof_rise)
            arc = 2.0 * r * math.asin(min(1.0, span / (2.0 * r)))
            a_roof = arc * run
        else:
            a_roof = a_floor
        return a_floor, a_walls, a_roof
    dia = geom.diameter if geom.diameter is not None else geom.width
    radius = 0.5 * dia
    a_walls = math.pi * dia * geom.height
    if geom.roof_form == "dome" and geom.roof_rise > 0.0:
        a_roof = math.pi * (radius * radius + geom.roof_rise * geom.roof_rise)
    else:
        a_roof = a_floor
    return a_floor, a_walls, a_roof


def _rated_power_from_spec(spec: KilnSpec) -> tuple[float | None, str]:
    if spec.elements:
        total = 0.0
        for el in spec.elements:
            if el.power is not None and math.isfinite(el.power.point) and el.power.point > 0.0:
                total += float(el.power.point)
            elif (
                el.voltage is not None
                and el.current is not None
                and math.isfinite(el.voltage.point)
                and math.isfinite(el.current.point)
                and el.voltage.point > 0.0
                and el.current.point > 0.0
            ):
                total += float(el.voltage.point) * float(el.current.point)
        if total > 0.0:
            return total, "spec.elements"

    if spec.burners:
        total = 0.0
        all_rated = True
        for b in spec.burners:
            if b.count is not None and b.rating is not None and math.isfinite(b.rating.point):
                total += float(b.count.point) * float(b.rating.point)
            else:
                all_rated = False
        if all_rated and total > 0.0:
            return total, "spec.burners"

    if spec.oil_drips:
        total = 0.0
        for od in spec.oil_drips:
            if od.rate is not None and math.isfinite(od.rate.point) and od.rate.point > 0.0:
                cnt = (
                    float(od.count.point)
                    if od.count is not None and math.isfinite(od.count.point)
                    else 1.0
                )
                total += max(cnt, 1.0) * float(od.rate.point) * _OIL_DENSITY_KG_M3 * 42.0e6
        if total > 0.0:
            return total, "spec.oil_drips"

    return None, "baseline-volume-balance"


def _extract_thermal_params(
    spec: KilnSpec,
    peak_ref_k: float,
) -> _ThermalModelParams:
    geom = geometry_summary_from_spec(spec)
    ch = spec.chambers[0]
    t_amb = ambient_from_spec(spec)
    shell_eps = shell_emissivity_from_spec(spec, ch.name)
    a_floor, a_walls, a_roof = _section_areas(geom)

    wall_layers: tuple[Layer, ...] = ()
    for wlin in ch.walls:
        found = _try_resolve_layers(wlin, spec)
        if found:
            wall_layers = found
            break

    roof_layers: tuple[Layer, ...] = ()
    roofs = spec.roofs_over(ch.name)
    for rf in roofs:
        for rlin in rf.linings:
            found = _try_resolve_layers(rlin, spec)
            if found:
                roof_layers = found
                break
        if roof_layers:
            break

    floor_layers = _try_resolve_layers(ch.floor_lining, spec)

    fallback_layers = wall_layers or roof_layers or floor_layers
    if not fallback_layers:
        raise NotModelledError(
            f"{spec.id}: no resolvable wall, roof, or floor lining layers with material/thickness"
        )

    sections: list[tuple[str, float, tuple[Layer, ...], Orientation]] = [
        ("walls", a_walls, wall_layers or fallback_layers, "vertical"),
        ("roof", a_roof, roof_layers or fallback_layers, "facing_up"),
        ("floor", a_floor, floor_layers or fallback_layers, "facing_down"),
    ]

    t_ref = max(t_amb + 25.0, 0.5 * (t_amb + max(peak_ref_k, t_amb + 50.0)))
    t_arr = np.array([t_ref], dtype=float)
    t_surf_est = min(t_amb + 80.0, t_ref)

    area_in_total = 0.0
    c_wall_total = 0.0
    g_cw_total = 0.0
    g_wo_wall_total = 0.0
    g_wo_out_total = 0.0
    steady_wall_loss = 0.0
    layer_names: list[str] = []

    for _sec_name, area, layers, orientation in sections:
        if area <= 0.0:
            continue
        area_in_total += area
        total_thick = sum(ly.thickness for ly in layers)
        r_wall_m2 = 0.0
        c_wall_m2 = 0.0
        for ly in layers:
            k_val = max(float(ly.conductivity.k_many(t_arr)[0]), 1e-4)
            cp_val = max(float(ly.heat_capacity.cp(t_arr)[0]), 100.0)
            r_wall_m2 += ly.thickness / k_val
            c_wall_m2 += ly.density * cp_val * ly.thickness
            if ly.name not in layer_names:
                layer_names.append(ly.name)

        char_len = max(geom.height, 0.25) if orientation == "vertical" else max(geom.width, 0.25)
        surf = StillAirSurface(orientation, char_len, shell_eps)
        h_out = max(surf.coefficient(t_surf_est, t_amb), 2.0)
        r_out_m2 = 1.0 / h_out

        c_wall_total += area * c_wall_m2
        g_cw_total += area / max(0.5 * r_wall_m2, 1e-4)
        g_wo_wall_total += area / max(0.5 * r_wall_m2, 1e-4)
        g_wo_out_total += area / r_out_m2

        if peak_ref_k > t_amb + 1.0:
            slabs = [Slab(ly.name, ly.thickness, ly.conductivity) for ly in layers]
            area_fn = linear_area(
                area,
                area * (1.0 + total_thick / max(char_len, 0.25)),
                total_thick,
            )
            try:
                res = solve_wall(slabs, peak_ref_k, t_amb, surf, area=area_fn)
                steady_wall_loss += float(res.heat_flow)
            except ValueError:
                steady_wall_loss += area * (peak_ref_k - t_amb) / max(r_wall_m2 + r_out_m2, 1e-4)

    r_cw = 1.0 / max(g_cw_total, 1e-4)
    r_wo_wall = 1.0 / max(g_wo_wall_total, 1e-4)
    r_wo_out = 1.0 / max(g_wo_out_total, 1e-4)
    u_base = 1.0 / (r_cw + r_wo_wall + r_wo_out)
    g_loss_base = _PARASITIC_LOSS_FRACTION * u_base

    # Chamber gas + ware/furniture thermal capacitance
    ware_mass_kg = geom.volume * _WARE_DENSITY_KG_M3
    if spec.firing is not None:
        for setting in spec.firing.settings:
            if (
                setting.mass is not None
                and math.isfinite(setting.mass.point)
                and setting.mass.point > 0.0
            ):
                ware_mass_kg = float(setting.mass.point)
                break
    c_chamber = geom.volume * _AIR_RHO_KG_M3 * _GAS_CP_J_KG_K + ware_mass_kg * _WARE_CP_J_KG_K

    rated_power_w, power_src = _rated_power_from_spec(spec)
    if rated_power_w is None:
        rated_power_w = max(
            geom.volume * _DEFAULT_POWER_DENSITY_W_M3,
            (u_base + g_loss_base) * max(peak_ref_k - t_amb, 100.0) * 1.4,
        )

    return _ThermalModelParams(
        chamber_name=geom.chamber_name,
        volume_m3=geom.volume,
        area_in_m2=area_in_total,
        ambient_k=t_amb,
        c_chamber_j_k=c_chamber,
        c_wall_j_k=c_wall_total,
        r_cw_k_w=r_cw,
        r_wo_wall_k_w=r_wo_wall,
        r_wo_out_k_w=r_wo_out,
        g_loss_w_k=g_loss_base,
        rated_power_w=rated_power_w,
        rated_power_source=power_src,
        steady_wall_loss_w=steady_wall_loss,
        peak_ref_k=peak_ref_k,
        layer_summary=", ".join(layer_names),
    )


def _baseline_input_power_profile(
    log: ParsedFiringLog,
    params: _ThermalModelParams,
) -> NDArray[np.float64]:
    """Construct open-loop heater/burner power W(t) independent of measured temperature error."""
    n = len(log.time_s)
    power = np.zeros(n, dtype=float)
    has_duty = any(d is not None for d in log.duty_fraction)
    if has_duty:
        last_duty = 0.0
        for i, d in enumerate(log.duty_fraction):
            if d is not None:
                last_duty = d
            power[i] = params.rated_power_w * last_duty
        return power

    has_setpoint = any(sp is not None for sp in log.setpoint_k)
    if has_setpoint:
        # Proportional tracking demand against setpoint using only baseline kiln conductance
        sp_vals: list[float] = []
        last_sp = log.temp_k[0]
        for sp in log.setpoint_k:
            if sp is not None:
                last_sp = sp
            sp_vals.append(last_sp)
        u_eff = (
            1.0 / (params.r_cw_k_w + params.r_wo_wall_k_w + params.r_wo_out_k_w) + params.g_loss_w_k
        )
        for i in range(n):
            if i == 0:
                d_sp_dt = 0.0
            else:
                dt = max(log.time_s[i] - log.time_s[i - 1], 1e-6)
                d_sp_dt = (sp_vals[i] - sp_vals[i - 1]) / dt
            p_req = (params.c_chamber_j_k + 0.35 * params.c_wall_j_k) * max(
                d_sp_dt, 0.0
            ) + u_eff * max(sp_vals[i] - params.ambient_k, 0.0)
            if d_sp_dt < -1e-4:
                p_req *= 0.15
            power[i] = float(np.clip(p_req, 0.0, params.rated_power_w))
        return power

    # Generic log without duty or setpoint: constant baseline firing power until peak
    peak_idx = int(np.argmax(np.asarray(log.temp_k, dtype=float)))
    u_eff = 1.0 / (params.r_cw_k_w + params.r_wo_wall_k_w + params.r_wo_out_k_w) + params.g_loss_w_k
    for i in range(n):
        if i <= peak_idx:
            power[i] = params.rated_power_w
        else:
            power[i] = 0.1 * u_eff * max(log.temp_k[peak_idx] - params.ambient_k, 0.0)
    return power


def _simulate_two_node(
    time_s: Sequence[float],
    power_w: NDArray[np.float64],
    t_initial_k: float,
    params: _ThermalModelParams,
    conductivity_scale: float,
    loss_scale: float,
) -> NDArray[np.float64]:
    """Implicit 2-node Backward Euler transient response of chamber+ware and wall nodes."""
    n = len(time_s)
    t_out = np.empty(n, dtype=float)
    t_c = float(t_initial_k)
    t_w = float(t_initial_k)
    t_out[0] = t_c

    g_cw = conductivity_scale / params.r_cw_k_w
    g_wo = 1.0 / (params.r_wo_wall_k_w / conductivity_scale + params.r_wo_out_k_w / loss_scale)
    g_loss = loss_scale * params.g_loss_w_k
    t_amb = params.ambient_k
    c_c = params.c_chamber_j_k
    c_w = params.c_wall_j_k

    for i in range(1, n):
        dt = float(time_s[i] - time_s[i - 1])
        a11 = c_c / dt + g_cw + g_loss
        a12 = -g_cw
        a21 = -g_cw
        a22 = c_w / dt + g_cw + g_wo
        b1 = (c_c / dt) * t_c + float(power_w[i]) + g_loss * t_amb
        b2 = (c_w / dt) * t_w + g_wo * t_amb
        det = a11 * a22 - a12 * a21
        t_c = (b1 * a22 - a12 * b2) / det
        t_w = (a11 * b2 - b1 * a21) / det
        t_out[i] = t_c

    return t_out


def _ramp_rate_mae(
    time_s: Sequence[float],
    measured_k: NDArray[np.float64],
    predicted_k: NDArray[np.float64],
) -> float:
    dt_hr = np.diff(np.asarray(time_s, dtype=float)) / 3600.0
    meas_rate = np.diff(measured_k) / dt_hr
    pred_rate = np.diff(predicted_k) / dt_hr
    return float(np.mean(np.abs(meas_rate - pred_rate)))


def _downsample_indices(n: int, max_points: int) -> list[int]:
    if n <= max_points:
        return list(range(n))
    idx = np.linspace(0, n - 1, num=max_points, dtype=int)
    return sorted({int(v) for v in idx})


def simulate_firing_log_response(
    spec: KilnSpec,
    log: ParsedFiringLog,
    *,
    conductivity_scale: float = 1.0,
    loss_scale: float = 1.0,
    reference_peak_k: float | None = None,
) -> tuple[float, ...]:
    """Run the baseline 2-node thermal model on ``log`` inputs at given scale factors."""
    ref_peak = float(max(log.temp_k)) if reference_peak_k is None else float(reference_peak_k)
    params = _extract_thermal_params(spec, ref_peak)
    power_w = _baseline_input_power_profile(log, params)
    pred = _simulate_two_node(
        log.time_s,
        power_w,
        log.temp_k[0],
        params,
        conductivity_scale=conductivity_scale,
        loss_scale=loss_scale,
    )
    return tuple(float(v) for v in pred)


def compare_and_calibrate_firing_log(
    spec: KilnSpec,
    log: ParsedFiringLog,
    *,
    calibrate: bool = True,
    max_trace_points: int = DEFAULT_MAX_TRACE_POINTS,
) -> FiringLogComparison:
    """Compare a parsed firing log against a ``KilnSpec`` and optionally fit wall/loss scales.

    Uses a 2-node implicit Backward Euler thermal model seeded directly from ``spec`` geometry,
    library wall layers, ambient temperature, and rated heating power (never fabricating missing
    geometry or wall layers — raises ``NotModelledError`` when absent). When ``calibrate=True``,
    fits bounded ``(conductivity_scale in [0.6, 1.6], loss_scale in [0.6, 1.8])`` using
    ``scipy.optimize.least_squares``.
    """
    if len(log.time_s) < MIN_POINTS:
        raise ValueError(
            f"firing log requires >= {MIN_POINTS} points for comparison, got {len(log.time_s)}"
        )
    if max_trace_points < 2:
        raise ValueError(f"max_trace_points must be >= 2, got {max_trace_points}")

    measured_k = np.asarray(log.temp_k, dtype=float)
    measured_peak_k = float(np.max(measured_k))
    params = _extract_thermal_params(spec, measured_peak_k)
    power_w = _baseline_input_power_profile(log, params)

    baseline_k = _simulate_two_node(
        log.time_s,
        power_w,
        float(measured_k[0]),
        params,
        conductivity_scale=1.0,
        loss_scale=1.0,
    )
    diff_base = baseline_k - measured_k
    rmse_k = float(np.sqrt(np.mean(diff_base * diff_base)))
    rmse_f = rmse_k * 1.8
    max_abs_error_k = float(np.max(np.abs(diff_base)))
    ramp_mae = _ramp_rate_mae(log.time_s, measured_k, baseline_k)
    duration_hr = float((log.time_s[-1] - log.time_s[0]) / 3600.0)

    cond_scale = 1.0
    loss_scale = 1.0
    calibrated_k = baseline_k
    cal_rmse_k = rmse_k
    cal_nfev = 0

    if calibrate:

        def _residuals(vec: NDArray[np.float64]) -> NDArray[np.float64]:
            pred = _simulate_two_node(
                log.time_s,
                power_w,
                float(measured_k[0]),
                params,
                conductivity_scale=float(vec[0]),
                loss_scale=float(vec[1]),
            )
            return pred - measured_k

        fit = least_squares(
            _residuals,
            x0=np.array([1.0, 1.0], dtype=float),
            bounds=(
                np.array([CONDUCTIVITY_SCALE_BOUNDS[0], LOSS_SCALE_BOUNDS[0]], dtype=float),
                np.array([CONDUCTIVITY_SCALE_BOUNDS[1], LOSS_SCALE_BOUNDS[1]], dtype=float),
            ),
            method="trf",
        )
        cond_scale = float(fit.x[0])
        loss_scale = float(fit.x[1])
        cal_nfev = int(fit.nfev)
        calibrated_k = _simulate_two_node(
            log.time_s,
            power_w,
            float(measured_k[0]),
            params,
            conductivity_scale=cond_scale,
            loss_scale=loss_scale,
        )
        diff_cal = calibrated_k - measured_k
        cal_rmse_k = float(np.sqrt(np.mean(diff_cal * diff_cal)))

    cal_rmse_f = cal_rmse_k * 1.8
    keep = _downsample_indices(len(log.time_s), max_trace_points)
    t0 = log.time_s[0]
    trace = tuple(
        FiringLogTracePoint(
            time_hr=float((log.time_s[i] - t0) / 3600.0),
            measured_c=float(measured_k[i] - 273.15),
            predicted_c=float(baseline_k[i] - 273.15),
            calibrated_c=float(calibrated_k[i] - 273.15),
        )
        for i in keep
    )

    steps: list[Step] = [
        Step(
            name="Firing log ingestion",
            value=f"{log.format_name}: {len(log.time_s)} points over {duration_hr:.2f} hr",
            inputs={
                "measured_peak": f"{measured_peak_k - 273.15:.1f} °C",
                "t_initial": f"{measured_k[0] - 273.15:.1f} °C",
                "warnings": str(len(log.warnings)),
            },
            reference="kilndesigner.v2.firing_logs.parse_firing_log",
        ),
        Step(
            name="Baseline 2-node thermal model",
            value=(
                f"C_c={params.c_chamber_j_k / 1e3:.1f} kJ/K, C_w={params.c_wall_j_k / 1e3:.1f} kJ/K"
            ),
            formula=(
                "C_c·dT_c/dt = P(t) - (T_c-T_w)/R_cw - G_loss·(T_c-T_amb); "
                "C_w·dT_w/dt = (T_c-T_w)/R_cw - (T_w-T_amb)/R_wo"
            ),
            inputs={
                "chamber": params.chamber_name,
                "volume": f"{params.volume_m3:.3f} m³",
                "envelope_area": f"{params.area_in_m2:.2f} m²",
                "layers": params.layer_summary,
                "rated_power": f"{params.rated_power_w / 1e3:.2f} kW ({params.rated_power_source})",
                "steady_wall_loss_at_peak": f"{params.steady_wall_loss_w / 1e3:.2f} kW",
            },
            reference="kilndesigner.v2.heat.from_spec + kilndesigner.thermal.wall.solve_wall",
        ),
        Step(
            name="Baseline fit error",
            value=f"RMSE {rmse_k:.1f} K ({rmse_f:.1f} °F)",
            inputs={
                "max_abs_error": f"{max_abs_error_k:.1f} K",
                "ramp_rate_mae": f"{ramp_mae:.1f} °C/hr",
                "predicted_peak": f"{float(np.max(baseline_k)) - 273.15:.1f} °C",
            },
        ),
    ]
    if calibrate:
        steps.append(
            Step(
                name="Bounded wall/loss calibration",
                value=(
                    f"conductivity_scale={cond_scale:.3f}, loss_scale={loss_scale:.3f} "
                    f"(RMSE {cal_rmse_k:.1f} K / {cal_rmse_f:.1f} °F)"
                ),
                formula="scipy.optimize.least_squares(trf) over [0.6, 1.6] × [0.6, 1.8]",
                inputs={
                    "nfev": str(cal_nfev),
                    "baseline_rmse_k": f"{rmse_k:.2f} K",
                    "calibrated_rmse_k": f"{cal_rmse_k:.2f} K",
                },
                reference="scipy.optimize.least_squares",
            )
        )

    return FiringLogComparison(
        format_name=log.format_name,
        point_count=len(log.time_s),
        duration_hours=duration_hr,
        rmse_k=rmse_k,
        rmse_f=rmse_f,
        max_abs_error_k=max_abs_error_k,
        measured_peak_c=measured_peak_k - 273.15,
        predicted_peak_c=float(np.max(baseline_k)) - 273.15,
        ramp_rate_mae_c_hr=ramp_mae,
        calibrated=calibrate,
        conductivity_scale=cond_scale,
        loss_scale=loss_scale,
        calibrated_rmse_k=cal_rmse_k,
        calibrated_rmse_f=cal_rmse_f,
        warnings=log.warnings,
        trace=trace,
        steps=tuple(steps),
    )


__all__ = [
    "CONDUCTIVITY_SCALE_BOUNDS",
    "LOSS_SCALE_BOUNDS",
    "MAX_TEMP_K",
    "MIN_POINTS",
    "MIN_TEMP_K",
    "FiringLogComparison",
    "FiringLogTracePoint",
    "LogFormatHint",
    "LogFormatName",
    "ParsedFiringLog",
    "compare_and_calibrate_firing_log",
    "parse_firing_log",
    "simulate_firing_log_response",
]
