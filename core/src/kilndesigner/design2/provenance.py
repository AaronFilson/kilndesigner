"""Honest provenance for reference designs (ADR 0018, revision 2).

A reference design's record must say where each fact comes from, and say so in its own words, or
say that it isn't known. ``provenance_problems`` lists what passes for a source and isn't one:

- a source that isn't a source of the kiln: a v1 design file, "the present design", the old
  dataset;
- printed words copied onto a word or a qualifier from another value of another meaning (the
  part's own source, a sibling's dimension label): a qualifier's printed words are its own;
- a datum, a book name, a gap, a variant, a stoking side, an opening's surface, or a position
  written as a datum or a face alone, without a source;
- a position's distance without its ``from``.

What each status requires, every qualifier a field's type asks (a size's faces or ends, a length's
``measured`` where the kiln climbs) and every field a consumer reads are revision 3's, worked out
from the schema rather than from lists (``sources.py``); a reason that is a stock phrase standing
for none is refused there by its status's rule (a reason alone is no basis), the phrases kept as
tests (A1).

Each such value is either sourced in its own words or written as not given; never a borrowed
quote.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from kilndesigner.design2.frame import Datum, Offset
from kilndesigner.design2.parts import Firebox, Floor, Opening, Stretch, Surface
from kilndesigner.design2.values import Source, Valued, dimension_of, kind_of
from kilndesigner.design2.walk import nodes

if TYPE_CHECKING:
    from kilndesigner.design2.design import Design

FORBIDDEN = [
    r"\bv1\b[^.;]*\b(?:design|file)\b",
    r"the present design",
    r"the old design",
    r"reference_kilns",
    r"examples/olsen",
    r"\bthe dataset\b",
    r"\bround[- ]1\b",
]
"""What isn't a source of the kiln: the v1 design files, the present design, the old dataset."""

TEXT_FIELDS = ("reason", "printed", "nominal_why", "spread", "against")
WORDS = (str, bool)


def _matches(patterns: list[str], text: str) -> str | None:
    for p in patterns:
        if re.search(p, text.strip(), flags=re.IGNORECASE):
            return p
    return None


def _text_problems(path: str, s: BaseModel) -> list[str]:
    out: list[str] = []
    for name in TEXT_FIELDS:
        x = getattr(s, name, None)
        texts = x if isinstance(x, list) else [x]
        for text in texts:
            if isinstance(text, str) and _matches(FORBIDDEN, text):
                out.append(f"{path}.{name}: {text!r} cites what isn't a source of the kiln")
    return out


def _word_value(v: Valued[Any]) -> bool:
    kind = kind_of(v)
    return kind is not None and dimension_of(kind) is None and kind not in (int, float)


def _key(d: Design, v: Source, path: str, text: str) -> str | None:
    """The sources table's key whose printed words a source's are: a block's own key, or the
    block a value cites (``src``, followed) where its words are the block's; None for words
    written on a value alone."""
    if path.startswith("sources.") and path.count(".") == 1:
        return path.removeprefix("sources.")
    key, seen = v.src, set[str]()
    while key is not None and key in d.sources and key not in seen:
        seen.add(key)
        block = d.sources[key]
        if block.printed is not None and block.printed.strip() == text:
            return key
        key = block.src
    return None


def provenance_problems(d: Design) -> list[str]:
    out: list[str] = []
    printed: dict[str, list[tuple[str, str, str | None]]] = {}
    exempt = _zero_offsets(d)
    for node in nodes(d):
        v, path, parent = node.value, node.path, node.parent
        if isinstance(v, Source):
            out += _text_problems(path, v)
            text = v.printed
            if text and (v.status == "printed" or v.src is not None):
                where = printed.setdefault(text.strip(), [])
                where.append((path, node.field, _key(d, v, path, text.strip())))
        if isinstance(v, Valued) and v.borrowed is not None:
            lent = v.borrowed if isinstance(v.borrowed, list) else [v.borrowed]
            for b in lent:
                out += [
                    p.replace(".reason", ".borrowed.why")
                    for p in _text_problems(path, _Why(reason=b.why))
                ]
        if isinstance(v, Datum) and v.source is None:
            out.append(f"{path}: a datum says where it comes from (source)")
        if isinstance(v, Offset):
            out += _offset_problems(d, node.path, v, parent, exempt)
        if isinstance(v, Stretch) and v.source is None:
            out.append(f"{path}: a stretch of floor says why its levels are as given (source)")
        if isinstance(v, Opening) and isinstance(v.in_, Surface) and v.in_.source is None:
            out.append(f"{path}.in: say why the opening is on that surface (source)")
        if isinstance(v, Firebox) and v.stoking.source is None and not v.stoking.sourced:
            out.append(f"{path}.stoking: say why it is stoked from those faces (source)")
    out += _copied(d, printed)
    for i, nb in enumerate(d.frame.book_names):
        if nb.source is None:
            out.append(f"frame.book_names[{i}] ({nb.book} → {nb.frame}): give its source")
    for i, g in enumerate(d.gaps):
        if g.source is None:
            out.append(f"gaps[{i}] ({g.what}): give where the book shows what it says of it")
    for key, var in d.variants.items():
        if var.source is None:
            out.append(f"variants.{key}: give its source")
        if var.applies is not None and var.applies.source is None:  # c2-39: a sourced condition
            out.append(f"variants.{key}.applies: give where the book gives the condition (source)")
    return out


class _Why(BaseModel):
    reason: str


def _zero_offsets(d: Design) -> set[int]:
    """The Offsets that define the origin (frame.zero's), which need no source of their own."""
    out: set[int] = set()
    for path in (d.frame.zero or {}).values():
        head, _, face = path.partition(".")
        part = d.parts.get(head)
        field = {"front": "x_from"}.get(face, face)
        o = getattr(part, field, None) if part is not None and field else None
        if isinstance(o, Offset):
            out.add(id(o))
        datum = d.datums.get(path)
        if datum is not None:
            out.add(id(datum.at))
    return out


def _offset_problems(
    d: Design, path: str, o: Offset, parent: BaseModel | None, exempt: set[int]
) -> list[str]:
    out: list[str] = []
    if isinstance(parent, Datum | Stretch) or id(o) in exempt or o.source is not None:
        bare_ok = True
    else:
        bare_ok = False
    if o.by is None and not bare_ok:
        out.append(f"{path}: a position written as {o.from_!r} alone: say why it is there (source)")
    if o.by is not None and "from_" not in o.model_fields_set:
        out.append(
            f"{path}: say what the distance is measured from (from: origin, a datum, a face)"
        )
    return out


def sloping(d: Design) -> bool:
    """Whether a floor of the design slopes: a stretch whose level at its end isn't its start's."""
    for part in d.parts.values():
        floor = getattr(part, "floor", None)
        if isinstance(floor, Floor):
            for s in floor.stretches.values():
                if s.z.model_dump() != s.z_end.model_dump():
                    return True
    return False


def _copied(d: Design, printed: dict[str, list[tuple[str, str, str | None]]]) -> list[str]:
    """Printed words on a word or a qualifier that another value of another meaning carries,
    written on it alone. Values citing one block of the sources table for its printed words
    aren't copies of one another, nor of the block (final-fixes item 9: one printed sentence
    sources several values through one src key); words written inline on values of different
    meanings, citing no block for them, are."""
    out: list[str] = []
    words = {
        n.path: n.value for n in nodes(d) if isinstance(n.value, Valued) and _word_value(n.value)
    }
    for text, where in printed.items():
        fields = {f for _, f, _ in where}
        if len(fields) < 2:
            continue
        for path, field, key in where:
            if path in words:
                others = [
                    p for p, f, k in where if p != path and f != field and (key is None or k != key)
                ]
                said = str(getattr(words[path], "value", "") or "").lower().split("-")
                own = any(w and w in text.lower() for w in said)  # a label naming the value itself
                if others and not own:
                    out.append(
                        f"{path}: its printed words {text[:60]!r} are {others[0]}'s: give this "
                        "value's own words, or its own status (drawing, assumed, not-stated)"
                    )
    return out


__all__ = ["FORBIDDEN", "provenance_problems", "sloping"]
