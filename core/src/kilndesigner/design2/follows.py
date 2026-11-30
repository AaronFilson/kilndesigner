"""Designs that follow other designs, and values borrowed from them (revision 3, A4; revision 5,
R5-9: Phase 4's holes in both).

A design (a template, a version, a kit) may follow another design beside it (``follows``). The
other's values are worked in when the design is read from its folder (``loader.load``), each
keeping its own source, and this design's own values stand over them:

- the parts by name, field by field, as a copy (``like``) takes a part's (a part of another kind
  replaces it whole), a field's fields by key at every depth, so a version changing one layer
  needn't restate its walls (``deep``);
- the tables (sources, answers, constants, rules, mixes, datums, neighbours, sets, questions,
  variants) entry by entry, each entry whole;
- the frame, the firing and the site by key at every depth;
- the lists of what the book leaves out (``not_modelled``, by its fact; ``gaps``, by what is
  missing) entry by entry, this design's after the other's;
- anything else whole. A value, a position and anything carrying its own source are taken whole,
  never merged with the other's, so a source never stands on another's value.

``drop`` leaves out what this design doesn't take: a part by its name, or anything else by its path
(a part's field, ``box.walls.ends``; a table's entry, ``questions.ring``, ``variants.fast``; an
entry of a list, ``not_modelled[2]``, ``gaps[0]``, counted in the other's list). Its schema, name
and mode are its own, and so is ``reference``: the other design's record of the book's kiln is
never taken (a user's design names none; a reference design names its own). What it takes keeps
the other's findings and rows, which are the other's (``Design.inherited``).

A value borrowed from another design (``borrowed``), wherever it sits (a variant's values among
them), resolves where that design is beside it: its path names a value there (in one of its
variants, ``variants.<name>.<path>``), and the value is the one found there, like with like: as
written (its qualifiers the same) or as resolved (each by its own design's walls), its band and
point, or, taken as a band's point, that point; words, a cone's band among them, word for word. So
a correction to the source reaches every borrower or refuses it. A design named that isn't beside
it is reported by the status checks (``sources.py``): its link doesn't resolve, so it is no basis.

The writer writes a following design whole, its link kept; read back with its folder, its own
values stand over the other's, so it reads the same.
"""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Callable
from typing import Any

from kilndesigner.design2.derive import NotGivenError, Q, Resolver
from kilndesigner.design2.design import Design, effective
from kilndesigner.design2.values import Borrowed, Reading, Source, Sourced, Valued
from kilndesigner.design2.walk import nodes
from kilndesigner.units import format_quantity

OWN = frozenset({"schema", "name", "mode", "follows", "reference"})
"""A design's own, never taken from the design it follows."""
TABLES = frozenset(
    {"sources", "answers", "constants", "rules", "mixes", "datums", "neighbours", "sets"}
    | {"questions", "variants"}
)
"""Tables taken entry by entry, each entry whole."""
FIELDS = frozenset({"frame", "firing", "site"})
"""Records taken by key at every depth."""
LISTS: dict[str, str] = {"not_modelled": "fact", "gaps": "what"}
"""Lists taken entry by entry, by the field that names an entry: this design's entry over the
other's of that name, its new ones after the other's."""

WHOLE = frozenset(
    {"value", "least", "most", "derive", "same_as", "solve", "not_given", "readings"}
    | {"status", "src", "from", "by", "source", "ledger"}
)
"""The keys of a mapping that is taken whole, never merged with the other's: a value, a
position, or anything carrying its own source, so a source never stands on another's value."""


def link(data: dict[str, Any]) -> tuple[str, list[str]] | None:
    """The design a design's data follows, and what it drops; None where it follows none."""
    found: Any = data.get("follows")
    if isinstance(found, str):
        return found, []
    if isinstance(found, dict) and isinstance(found.get("design"), str):  # pyright: ignore[reportUnknownMemberType]
        drop: Any = found.get("drop", [])  # pyright: ignore[reportUnknownMemberType]
        return str(found["design"]), [str(p) for p in drop] if isinstance(drop, list) else []  # pyright: ignore[reportUnknownVariableType]
    return None


def _whole(x: Any) -> bool:
    return not isinstance(x, dict) or bool(WHOLE & set(x))  # pyright: ignore[reportUnknownArgumentType]


def deep(theirs: Any, mine: Any) -> Any:
    """This design's over the other's by key at every depth (R5-9): a mapping merged with the
    other's of that key, a value, a position, a source and a list taken whole."""
    if _whole(theirs) or _whole(mine):
        return copy.deepcopy(mine)
    out: dict[str, Any] = dict(theirs)
    for k, v in mine.items():
        out[k] = deep(theirs[k], v) if k in theirs else copy.deepcopy(v)
    return out


def _listed(theirs: list[Any], mine: list[Any], key: str) -> list[Any]:
    """A list's entries: the other's, each replaced by this design's of the same name, then this
    design's new ones."""
    named = {str(e.get(key)): e for e in mine if isinstance(e, dict)}
    out = [
        copy.deepcopy(named.pop(str(e.get(key)), e)) if isinstance(e, dict) else e for e in theirs
    ]
    taken = {id(e) for e in named.values()}
    return out + [copy.deepcopy(e) for e in mine if not isinstance(e, dict) or id(e) in taken]


def _dropped(out: dict[str, Any], drop: list[str], name: str) -> None:
    """Leave out what a following design drops (R5-9): a part by its name, anything else by its
    path in the other's design (its last name a key or a list's item, counted in the other's
    list), an item of one list after another from the last."""
    from kilndesigner.design2.derive import path_tokens

    parts: dict[str, Any] = out.setdefault("parts", {})
    items: list[tuple[list[Any], int, str]] = []
    for p in drop:
        if p in parts:
            del parts[p]
            continue
        tokens = path_tokens(p)
        head = tokens[0]
        here: Any = (
            parts
            if head in parts
            else out.get("datums", {})
            if head in out.get("datums", {})
            else out
        )
        ok = True
        for tok in tokens[:-1]:
            if not (isinstance(here, dict | list) and _has(here, tok)):  # pyright: ignore[reportUnknownArgumentType]
                ok = False
                break
            here = here[tok]  # pyright: ignore[reportUnknownVariableType, reportArgumentType, reportCallIssue]
        last = tokens[-1]
        if not ok or not isinstance(here, dict | list) or not _has(here, last):  # pyright: ignore[reportUnknownArgumentType]
            what = "in it" if len(tokens) > 1 else "one of its parts"
            raise ValueError(f"it follows {name} and drops {p}, which isn't {what}")
        if isinstance(here, list):
            items.append((here, int(last), p))  # pyright: ignore[reportUnknownArgumentType]
        else:
            del here[last]
    for here, i, _ in sorted(items, key=lambda t: t[1], reverse=True):
        del here[i]


def _has(here: dict[str, Any] | list[Any], tok: str | int) -> bool:
    if isinstance(here, list):
        return isinstance(tok, int) and 0 <= tok < len(here)
    return tok in here


def merged(base: dict[str, Any], own: dict[str, Any], name: str, drop: list[str]) -> dict[str, Any]:
    """The data of a design that follows ``base`` (the design ``name``): the base's values under
    its own (the module's docstring), what it drops left out."""
    out: dict[str, Any] = {k: copy.deepcopy(v) for k, v in base.items() if k not in OWN}
    _dropped(out, drop, name)
    parts: dict[str, Any] = out.setdefault("parts", {})
    for key, mine in own.items():
        theirs = out.get(key)
        if key == "parts" and isinstance(mine, dict):
            for p, spec in mine.items():  # pyright: ignore[reportUnknownVariableType]
                was: Any = parts.get(str(p))  # pyright: ignore[reportUnknownArgumentType]
                if (
                    isinstance(was, dict)
                    and isinstance(spec, dict)
                    and spec.get("kind", was.get("kind")) == was.get("kind")  # pyright: ignore[reportUnknownMemberType]
                ):
                    whole = {**was}  # pyright: ignore[reportUnknownArgumentType]
                    for k, v in spec.items():  # pyright: ignore[reportUnknownVariableType]
                        whole[k] = deep(was[k], v) if k in was else copy.deepcopy(v)  # pyright: ignore[reportUnknownArgumentType]
                    parts[str(p)] = whole  # pyright: ignore[reportUnknownArgumentType]
                else:
                    parts[str(p)] = spec  # pyright: ignore[reportUnknownArgumentType]
        elif key in TABLES and isinstance(mine, dict) and isinstance(theirs, dict):
            out[key] = {**theirs, **mine}
        elif key in FIELDS and isinstance(mine, dict) and isinstance(theirs, dict):
            out[key] = deep(theirs, mine)
        elif key in LISTS and isinstance(mine, list) and isinstance(theirs, list):
            out[key] = _listed(theirs, mine, LISTS[key])  # pyright: ignore[reportUnknownArgumentType]
        else:
            out[key] = mine
    return out


def own_paths(own: dict[str, Any], merged: dict[str, Any]) -> tuple[frozenset[str], frozenset[str]]:
    """A following design's own paths (``walk.py``'s syntax) in its merged data, and those of them
    it writes whole (a value, a source, a list, a word): every record at or under one of these is
    its own, and every other it takes from the design it follows (R5-9). Its entries of a list
    taken entry by entry (``LISTS``) are found by their names in the merged list."""
    keys: set[str] = set()
    wholes: set[str] = set()

    def visit(x: Any, path: str) -> None:
        keys.add(path)
        if _whole(x):
            wholes.add(path)
            return
        for k, v in x.items():
            visit(v, f"{path}.{k}" if path else str(k))

    for key, value in own.items():
        if key == "parts" and isinstance(value, dict):
            for name, item in value.items():  # pyright: ignore[reportUnknownVariableType]
                keys.add(str(name))  # pyright: ignore[reportUnknownArgumentType]
                if not isinstance(item, dict):
                    wholes.add(str(name))  # pyright: ignore[reportUnknownArgumentType]
                    continue
                for k, v in item.items():  # pyright: ignore[reportUnknownVariableType]
                    visit(v, f"{name}.{k}")  # a part is taken field by field
        elif key == "datums" and isinstance(value, dict):
            for name in value:  # pyright: ignore[reportUnknownVariableType]
                keys.add(str(name))  # pyright: ignore[reportUnknownArgumentType]
                wholes.add(str(name))  # pyright: ignore[reportUnknownArgumentType]
        elif key in TABLES and isinstance(value, dict):
            for name in value:  # pyright: ignore[reportUnknownVariableType]
                keys.add(f"{key}.{name}")
                wholes.add(f"{key}.{name}")  # an entry is taken whole
        elif key in LISTS and isinstance(value, list):
            names = {str(e.get(LISTS[key])) for e in value if isinstance(e, dict)}  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
            for i, e in enumerate(merged.get(key, [])):
                if isinstance(e, dict) and str(e.get(LISTS[key])) in names:  # pyright: ignore[reportUnknownMemberType]
                    keys.add(f"{key}[{i}]")
                    wholes.add(f"{key}[{i}]")
        elif key not in OWN:
            visit(value, key)
    return frozenset(keys), frozenset(wholes)


def _lent(v: Source, d: Design) -> list[Borrowed]:
    found: Any = effective(d, v).get("borrowed") if isinstance(v, Valued) else v.borrowed
    if found is None:
        return []
    return list(found) if isinstance(found, list) else [found]  # pyright: ignore[reportUnknownArgumentType]


def _show(q: Q) -> str:
    s = q.span()
    if s.exact:
        return format_quantity(s.lo)
    point = "" if s.point is None else f" ({format_quantity(s.point)})"
    return f"{format_quantity(s.lo)} to {format_quantity(s.hi)}{point}"


def _close(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def _words(v: Valued[Any]) -> tuple[Any, ...]:
    return (v.value, v.least, v.most)


def lender(there: Design, path: str) -> tuple[Design, str]:
    """The design a borrowed path names its value in, and the path there: one of its variants,
    worked out as a design, where the path is ``variants.<name>.<path>`` (R5-9)."""
    if path.startswith("variants."):
        name, _, rest = path.removeprefix("variants.").partition(".")
        if name not in there.variants:
            raise ValueError(f"there is no variant {name} there")
        if not rest:
            raise ValueError(f"give the path of the value in the variant {name}")
        return there.with_variant(name), rest
    return there, path


def _hashed(where: str, v: Valued[Any]) -> str:
    """A node's path as a path names it: a reading as '<value>#<id>'."""
    return re.sub(r"\.readings\[\d+\]$", f"#{v.id}", where) if isinstance(v, Reading) else where


def _same(mine: Q | None, found: Q | None) -> str | None:
    """Why two worked values aren't one (their band and point, or the one a band's point), or
    None where they are."""
    if mine is None or found is None:
        return None if mine is found else "one of the two isn't given"
    if mine.rep.dimensionality != found.rep.dimensionality:
        return "they aren't values of one kind"
    lo, hi, point = mine.bounds()
    lo2, hi2, point2 = found.bounds()
    band = _close(lo, lo2) and _close(hi, hi2) and (point is point2 or _close(point, point2))
    its_point = _close(lo, hi) and _close(lo, point2)
    if band or its_point:
        return None
    return f"the value differs: {_show(mine)} here, {_show(found)} there"


def _worked(work: Callable[[], Q]) -> Q | None:
    try:
        return work()
    except NotGivenError:
        return None


QUALIFIERS = ("faces", "ends", "measured")
"""What a written length says it is measured between: two written alike are alike only with
these the same."""


def _differs(d: Design, where: str, v: Valued[Any], there: Design, b: Borrowed) -> str | None:
    """Why a borrowing value isn't the value its path names there, or None: like with like, its
    number as written against theirs as written (their qualifiers the same), or resolved against
    resolved, each by its own design's walls (R5-9); words, a cone's band among them, word for
    word."""
    assert b.path is not None
    try:
        lent, path = lender(there, b.path)
    except ValueError as e:
        return f"no value there is named so ({e})"
    r = Resolver(lent)
    try:
        theirs, _, _ = r.find(path)
    except NotGivenError:
        theirs = None
    except ValueError as e:
        return f"no value there is named so ({e})"
    if isinstance(theirs, Sourced) and theirs.readings is not None:
        if theirs.open:
            return "it is an open conflict there, none of its readings taken: borrow one (path#id)"
        theirs = theirs.taken  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    worded = any(isinstance(x, str) for x in _words(v)) or (
        isinstance(theirs, Valued) and any(isinstance(x, str) for x in _words(theirs))  # pyright: ignore[reportUnknownArgumentType]
    )
    if worded:
        if isinstance(theirs, Valued) and _words(v) == _words(theirs):  # pyright: ignore[reportUnknownArgumentType]
            return None
        return "the words differ"
    mine_r = Resolver(d)
    written = _same(
        _worked(lambda: mine_r.value(v, where)),
        _worked(lambda: r.path(f"{path}.written") if isinstance(theirs, Valued) else r.path(path)),
    )
    alike = not isinstance(theirs, Valued) or all(
        getattr(v, q) == getattr(theirs, q)  # pyright: ignore[reportUnknownArgumentType]
        for q in QUALIFIERS
    )
    if written is None and alike:
        return None
    resolved = _same(_worked(lambda: mine_r.path(_hashed(where, v))), _worked(lambda: r.path(path)))
    if resolved is None:
        return None
    return written if written is not None else resolved


def borrowed_problems(d: Design, other: Callable[[str], Design | None]) -> list[str]:
    """Each value borrowed from a design beside this one (``other`` gives it by name, or None),
    wherever it sits, a variant's values among them (each variant worked out as a design, R5-9),
    resolved there (A4): its path names a value there, and the value is the one found there."""
    out = _borrowed(d, other)
    for name in d.variants:
        own = set(out)
        out += [
            f"variants.{name}: {p}" for p in _borrowed(d.with_variant(name), other) if p not in own
        ]
    return out


def _borrowed(d: Design, other: Callable[[str], Design | None]) -> list[str]:
    out: list[str] = []
    for node in nodes(d):
        v = node.value
        if not isinstance(v, Source) or (isinstance(v, Sourced) and v.readings is not None):
            continue
        where = node.path or "(the design)"
        for b in _lent(v, d):
            there = other(b.kiln)
            if there is None:
                continue  # not beside it: the status checks say its link doesn't resolve
            if b.path is None:
                out.append(f"{where} borrows from {b.kiln}: give the path of what it takes there")
                continue
            if isinstance(v, Valued):
                why = _differs(d, where, v, there, b)
            else:
                try:
                    lent, path = lender(there, b.path)
                    Resolver(lent).find(path)
                    why = None
                except NotGivenError:
                    why = None
                except ValueError as e:
                    why = f"no value there is named so ({e})"
            if why is not None:
                out.append(f"{where} borrows {b.kiln}'s {b.path}, but {why}")
    return out


__all__ = [
    "FIELDS",
    "LISTS",
    "OWN",
    "TABLES",
    "borrowed_problems",
    "deep",
    "lender",
    "link",
    "merged",
    "own_paths",
]
