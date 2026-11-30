"""Writing a design one way (ADR 0018): the canonical form a design is read back from unchanged.

Every value is written in its shortest full form: a user's plain value plainly (``width: 8 ft``),
a position from a datum or a face as its name (``x_from: wall-1.back``), a quantity in its own
unit; a part that copies another (``like``) as what differs from the copy; fields in the order
the format defines them; a short mapping of plain things on one line, everything else in blocks.
"""

from __future__ import annotations

import datetime
import re
from typing import Any

import pint
import yaml

from kilndesigner.design2.design import Design
from kilndesigner.design2.mirror import KEPT, inherited
from kilndesigner.units import format_quantity, parse_quantity

WIDTH = 100


UNITS = {
    "us": {"[length]": "inch", "[temperature]": "degF", "[mass]": "lb"},
    "metric": {"[length]": "mm", "[temperature]": "degC", "[mass]": "kg"},
}
"""One unit per kind of quantity, by the design's units, so two files meaning one kiln write the
same: lengths in inches (millimetres), angles in degrees, ratios and shares in percent."""


def _unit(q: pint.Quantity, units: str) -> pint.Quantity:
    if q.dimensionless:
        root = str(q.to_root_units().units)
        return q.to("degree") if "radian" in root else q.to("percent")
    for dim, unit in UNITS[units].items():
        if q.check(dim) and not q.check("[length] ** 2"):
            return q.to(unit)
    return q


TEXT_KEYS = frozenset(
    {
        "printed",
        "reason",
        "says",
        "note",
        "words",
        "ask",
        "read",
        "meanwhile",
        "record",
        "what",
        "why",
        "fact",
        "is",
        "origin",
        "front",
        "spread",
        "against",
        "nominal_why",
        "rule",
        "region",
        "expr",
        "name",
        "book",
        "frame",
        "named",
        "value_text",
    }
)
"""Fields that hold words (the book's, the enterer's): never read as quantities."""
QUANTITY = re.compile(r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)? [A-Za-z_°]")


def _plain(x: Any, units: str | None = None, key: str = "") -> Any:
    """Quantities as text (in one unit per kind, where ``units`` is given: a quantity a value
    holds is already text, so it is read back and written in the kind's unit), dates as ISO
    text, everything else as it is, recursively. Words are never touched."""
    if isinstance(x, pint.Quantity):
        return format_quantity(_unit(x, units) if units else x)
    if isinstance(x, datetime.date):
        return x.isoformat()
    if isinstance(x, str) and units and key not in TEXT_KEYS and QUANTITY.match(x):
        try:
            q = parse_quantity(x)
        except Exception:
            return x
        kinds = ("[length]", "[temperature]", "[mass]")
        if any(q.check(k) for k in kinds) or (
            q.dimensionless and "radian" in str(q.to_root_units().units)
        ):
            return format_quantity(_unit(q, units))
        return x
    if isinstance(x, dict):
        return {str(k): _plain(v, units, str(k)) for k, v in x.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    if isinstance(x, list | tuple):
        return [_plain(v, units, key) for v in x]  # pyright: ignore[reportUnknownVariableType]
    return x


def _no_width(x: Any, key: str = "") -> Any:
    """A band of no width is a value; a rule's range is its printed words', written as they print
    it (R5-1): a rules entry, or an inline rule, whose least is its most keeps both (r4-14: one
    written back as a value broke every variant of its design)."""
    if key in ("rules", "rule"):
        return x
    if isinstance(x, list):
        return [_no_width(v) for v in x]  # pyright: ignore[reportUnknownVariableType]
    if not isinstance(x, dict):
        return x
    d: dict[str, Any] = {k: _no_width(v, str(k)) for k, v in x.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    if "least" in d and "most" in d and d["least"] == d["most"] and "value" not in d:
        d["value"] = d.pop("least")
        d.pop("most")
        d.pop("nominal", None)
        d.pop("nominal_why", None)
        d.pop("basis", None)
    return d


def _short(x: Any) -> Any:
    """A value with nothing but its value, as the value; a position from a datum or a face alone,
    as its name; a distance from the origin, as the distance."""
    if isinstance(x, list):
        return [_short(v) for v in x]  # pyright: ignore[reportUnknownVariableType]
    if not isinstance(x, dict):
        return x
    d: dict[str, Any] = {k: _short(v) for k, v in x.items()}  # pyright: ignore[reportUnknownVariableType]
    if list(d) == ["value"] and not isinstance(d["value"], dict | list):
        return d["value"]
    if d and set(d) <= {"from", "by"}:  # a position; an empty mapping stays one (r2-20)
        ref = d.get("from", "origin")
        by = d.get("by")
        if by is None:
            return ref
        if "from" not in d and isinstance(by, str) and not by[:1].isalpha():
            return by  # a distance from the origin written plainly stays plain; a stated from stays
    return d


KINDS = [
    "chamber",
    "roof",
    "wall",
    "firebox",
    "opening",
    "bag-wall",
    "post",
    "flue",
    "chimney",
    "damper",
    "restraint",
    "shell",
    "fuel",
    "burners",
    "gas-supply",
    "elements",
    "oil-drip",
    "moving",
]
"""The parts' written order: by kind, then by name."""


def design_data(design: Design, *, canonical: bool = True) -> dict[str, Any]:
    """The design's data in canonical form: one unit per kind, bands of no width as values, the
    parts by kind then name, a copy as what differs from what it copies (its kind kept), the
    explicit defaults dropped. ``canonical=False`` keeps the design's own units and order."""
    units = design.units if canonical else None
    # what was written, never a default filled in, and every field written kept (a stated
    # `from: origin` is a reference design's statement, so it isn't dropped as a default)
    raw = design.model_dump(by_alias=True, exclude_none=True, exclude_unset=True)
    data = _no_width(_plain(raw, units))
    data["schema"] = 2
    data["mode"] = design.mode
    parts: dict[str, Any] = data["parts"]
    full = {k: dict(v) for k, v in parts.items()}
    for name, part in parts.items():
        like = part.get("like")
        if like is None or like not in full:
            continue
        base = inherited(name, like, full[like], part.get("mirror") == "y")
        parts[name] = {
            k: v for k, v in part.items() if k in KEPT or k == "kind" or base.get(k) != v
        }
    if canonical:
        rank = {k: i for i, k in enumerate(KINDS)}
        data["parts"] = dict(
            sorted(parts.items(), key=lambda kv: (rank.get(kv[1]["kind"], 99), kv[0]))
        )
    order = list(Design.model_fields)
    aliases = {n: (f.alias or n) for n, f in Design.model_fields.items()}
    ranked = {aliases[n]: i for i, n in enumerate(order)}
    return {k: _short(data[k]) for k in sorted(data, key=lambda k: ranked.get(k, 99))}


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: Any) -> bool:
        return True  # a design writes each thing where it is: no anchors


def _leaf(x: Any) -> bool:
    return not isinstance(x, dict | list) or (
        isinstance(x, list) and all(not isinstance(v, dict | list) for v in x)  # pyright: ignore[reportUnknownVariableType]
    )


def _represent_dict(dumper: yaml.SafeDumper, data: dict[str, Any]) -> yaml.Node:
    flow = all(_leaf(v) for v in data.values())
    return dumper.represent_mapping("tag:yaml.org,2002:map", data.items(), flow_style=flow)


def _represent_list(dumper: yaml.SafeDumper, data: list[Any]) -> yaml.Node:
    flow = all(not isinstance(v, dict | list) for v in data)
    return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=flow)


def _represent_str(dumper: yaml.SafeDumper, data: str) -> yaml.Node:
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(dict, _represent_dict)
_Dumper.add_representer(list, _represent_list)
_Dumper.add_representer(str, _represent_str)


def dump(data: dict[str, Any], header: str = "") -> str:
    """Design data as YAML in the writer's layout. ``header``: comment lines to put first."""
    text = yaml.dump(
        _plain(data),
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        width=WIDTH,
        default_flow_style=False,
    )
    lead = "".join(f"# {line}\n" if line else "#\n" for line in header.splitlines())
    return lead + text


def write(design: Design, header: str = "") -> str:
    """The design as YAML, one way. ``header``: comment lines to put first (pointers only). A
    user's design is checked as it is written, as when it is read (A1 in user mode): what is found
    is its ``problems``, never a refusal."""
    from kilndesigner.design2.sources import user_problems

    design.found(user_problems(design))
    return dump(design_data(design), header)
