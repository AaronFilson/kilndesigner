"""Packaged read-only access to the 52-kiln reference dataset (``data/reference_kilns.yaml``).

Used by explicit-choice resolution (``v2.resolve``), post-hoc benchmark checks
(``v2.benchmarks``), reference-backed synthesis (``v2.synthesize``), and the API reference
metadata endpoint. Never silently substituted into strict ``design2`` / ``KilnSpec`` parsing.
"""

from __future__ import annotations

import re
from functools import cache
from importlib import resources
from typing import Any

import yaml
from pint import DimensionalityError, UndefinedUnitError

from kilndesigner.units import Q_, si

_GIVEN_STATUSES = frozenset({"printed", "derived"})
_COUNT_UNITS = frozenset(
    {"bundle", "shovel", "piece", "brick", "stoking", "firing", "burner", "chamber", "shelf"}
)
_CLOCK_RE = re.compile(r"^\d{1,2}:\d{2}$")


@cache
def load_reference_dataset() -> dict[str, Any]:
    """Load and cache the packaged ``reference_kilns.yaml`` dataset."""
    text = resources.files("kilndesigner.data").joinpath("reference_kilns.yaml").read_text("utf-8")
    raw = yaml.safe_load(text)
    if not isinstance(raw, dict):
        return {"kilns": {}, "extras": {}}
    return raw


def reference_kiln_ids() -> tuple[str, ...]:
    """Return sorted IDs of the 52 built reference kilns."""
    kilns = load_reference_dataset().get("kilns") or {}
    return tuple(sorted(str(k) for k in kilns))


def kiln_entry(kiln_id: str) -> dict[str, Any] | None:
    """Return the reference entry dict for ``kiln_id``, or ``None`` if absent."""
    kilns = load_reference_dataset().get("kilns") or {}
    entry = kilns.get(kiln_id)
    return entry if isinstance(entry, dict) else None


def facts_for(
    kiln_id: str,
    group: str,
    what: str | None = None,
    statuses: tuple[str, ...] = (),
) -> list[dict[str, Any]]:
    """Return matching fact dicts for ``kiln_id`` in ``group`` (filtered by what/statuses)."""
    entry = kiln_entry(kiln_id)
    if entry is None:
        return []
    raw_facts = entry.get(group)
    if not isinstance(raw_facts, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_facts:
        if not isinstance(item, dict):
            continue
        if what is not None and item.get("what") != what:
            continue
        if statuses and item.get("status") not in statuses:
            continue
        out.append(item)
    return out


def is_numeric_fact(fact: dict[str, Any]) -> bool:
    """True when ``fact['value']`` is a scalar number or a ``[lo, hi]`` numeric pair."""
    val = fact.get("value")
    if isinstance(val, list):
        return len(val) == 2 and all(
            isinstance(x, int | float) and not isinstance(x, bool) for x in val
        )
    return isinstance(val, int | float) and not isinstance(val, bool)


def fact_span(fact: dict[str, Any], unit: str) -> tuple[float, float] | None:
    """Convert a numeric fact's ``[lo, hi]`` value into ``unit`` (SI or compatible)."""
    if not is_numeric_fact(fact):
        return None
    raw = fact["value"]
    lo, hi = (float(raw[0]), float(raw[1])) if isinstance(raw, list) else (float(raw), float(raw))
    raw_unit = fact.get("unit")
    if not raw_unit or raw_unit in _COUNT_UNITS:
        return None
    try:
        return float(si(Q_(lo, str(raw_unit)), unit)), float(si(Q_(hi, str(raw_unit)), unit))
    except DimensionalityError, UndefinedUnitError, ValueError, TypeError:
        return None


def printed_burner_inputs(kiln_id: str) -> list[tuple[float, str]]:
    """Return printed burner inputs in Watts ``(watts, note)`` for ``kiln_id``."""
    totals = [
        f
        for f in facts_for(kiln_id, "heat", "burner_input", tuple(_GIVEN_STATUSES))
        if is_numeric_fact(f)
    ]
    out: list[tuple[float, str]] = []
    for tot in totals:
        span = fact_span(tot, "W")
        if span is not None:
            out.append(
                (0.5 * (span[0] + span[1]), f"{tot['status']} total ({tot.get('page', '')})")
            )
    if out:
        return out

    counts = [
        f
        for f in facts_for(kiln_id, "heat", "burner_count", tuple(_GIVEN_STATUSES))
        if is_numeric_fact(f)
    ]
    ratings = [
        f
        for f in facts_for(kiln_id, "heat", "burner_rating", tuple(_GIVEN_STATUSES))
        if is_numeric_fact(f)
    ]
    if not counts or not ratings:
        return []
    count_val = counts[0]["value"]
    n = float(count_val[0] if isinstance(count_val, list) else count_val)
    for rat in ratings:
        span = fact_span(rat, "W")
        if span is not None:
            watts = 0.5 * (span[0] + span[1])
            out.append(
                (
                    n * watts,
                    f"{n:g} burners ({counts[0].get('page', '')}) × "
                    f"{watts / 1000.0:.1f} kW ({rat.get('page', '')})",
                )
            )
    return out


def printed_firings(kiln_id: str) -> list[dict[str, Any]]:
    """Return printed firing logs/times/fuels grouped by firing label for ``kiln_id``."""
    times = [
        f
        for f in facts_for(kiln_id, "heat", "firing_time", tuple(_GIVEN_STATUSES))
        if is_numeric_fact(f)
    ]
    fuels = [
        f
        for f in facts_for(kiln_id, "heat", "fuel_per_firing", tuple(_GIVEN_STATUSES))
        if is_numeric_fact(f)
    ]
    logs = facts_for(kiln_id, "heat", "schedule", ("printed",))
    labels = sorted({str(f.get("firing", "")) for f in [*times, *fuels, *logs]})
    return [
        {
            "label": lbl,
            "times": [f for f in times if str(f.get("firing", "")) == lbl],
            "fuels": [f for f in fuels if str(f.get("firing", "")) == lbl],
            "schedules": [f for f in logs if str(f.get("firing", "")) == lbl],
        }
        for lbl in labels
    ]


__all__ = [
    "fact_span",
    "facts_for",
    "is_numeric_fact",
    "kiln_entry",
    "load_reference_dataset",
    "printed_burner_inputs",
    "printed_firings",
    "reference_kiln_ids",
]
