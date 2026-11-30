"""What each status requires, on every source in the design (revision 3, A1; revision 4, R4-2: by
structured fields only, never a ``reason`` or a ``note``, which are commentary).

Every ``Source`` node anywhere in the design is found by walking it (``walk.nodes``), never from a
list of where sources sit: values and their readings, band ends, derivation constants, positions,
datums, stretches, surfaces, stoking, book names, gaps, variants, not_modelled entries, questions,
and the own sources of a size's faces and ends and of a model's plain fields (final-fixes 4, 5).
Each status requires its fields, read with its cited blocks (``src``) under it:

- printed: its page and ``printed``, the words as printed;
- scaled: its page and figure, ``against`` (what it is scaled on: a sourced value, named by a path,
  a datum, a constant or a key of the sources table, so its status bears on the value's rank, c2-7)
  and its spread (a band, a derivation from a banded scale, or ``spread``); where the design holds
  a figure's scale (a constant scaled off it), every value scaled off that figure is derived from
  it, so their bands move together (B0.13);
- drawing: its page and figure, and what is drawn (``drawn``);
- derived: a derivation (on a value);
- inferred: what it rests on (``evidence``: paths, datums, sources keys or ledger rows, each
  resolving);
- assumed: a basis: a rule (with the condition this kiln meets), a borrowed value whose link
  resolves (the design it names beside this one, A4), or the owner's answer; an assumed
  derivation's basis is its constant's; a free-text reason alone isn't one, nor a derivation's
  ``rule`` (words for people), and where there is none the value is not given;
- owner: an answer, inline or by a key that resolves;
- proposed: the rule or the run that proposed it.

The same checks run in user mode on every value that claims a status; a plain value is the user's
own and free. Every field of prose (``Prose``) is checked for what isn't a source of the kiln: a
file path, a YAML file, v1, the dataset, an earlier entry, prototype, round or revision; and a
source's words for an engine's result (c2-5: "as v2 traces it", "the engine's"), which is never a
design's input.
"""

from __future__ import annotations

import contextlib
import re
from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin

import pint
from pydantic import BaseModel

from kilndesigner.design2 import rules
from kilndesigner.design2.design import Design, Question, effective
from kilndesigner.design2.frame import Axis
from kilndesigner.design2.values import (
    PROSE,
    Confirm,
    Constant,
    FieldSourced,
    Offset,
    OwnerAnswer,
    Reading,
    Rule,
    Source,
    Sourced,
    Takes,
    Valued,
    field_type,
    is_cone,
    is_prose,
    is_word,
    kind_of,
    runs_of,
    takes_of,
)
from kilndesigner.design2.walk import nodes
from kilndesigner.units import Q_

IMPRESSION = re.compile(r"\bseem(?:s|ed)?\b", re.IGNORECASE)
"""An impression named as a source, which a record's own prose may not do. Not a source's
``printed`` when enclosed in quotation marks (the book's own words, e.g. '"It seems that..."')
nor a question's ``ask`` (what a question asks about a figure may say what the scan seems to
draw; its ``meanwhile`` and ``record`` remain the author's prose)."""


def _is_quoted(text: str) -> bool:
    t = text.strip()
    return (t.startswith('"') and t.endswith('"')) or (
        t.startswith("\u201c") and t.endswith("\u201d")
    )


NOT_A_SOURCE: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[A-Za-z0-9_-]+[/\\][A-Za-z0-9_.-]+\.[a-z]{2,4}\b"), "a file path"),
    (re.compile(r"\.ya?ml\b", re.IGNORECASE), "a YAML file"),
    (re.compile(r"\bv1\b"), "v1"),
    (re.compile(r"\bthe dataset\b", re.IGNORECASE), "the dataset"),
    (re.compile(r"\breference_kilns\b"), "reference_kilns"),
    (
        re.compile(
            r"\b(?:the |an? )?(?:earlier|previous|old) (?:entry|prototype|round|revision)\b"
            r"|\b(?:prototype|revision) \d+\b|(?<!blind )(?<!\.md )(?<!§ )\bround \d+\b",
            re.IGNORECASE,
        ),
        "an earlier entry, prototype, round or revision",
    ),
    (re.compile(r"\bthe verdict'?s?\b", re.IGNORECASE), "a verdict"),
    (re.compile(r"\bthe kiln doc'?s?\b", re.IGNORECASE), "the kiln doc"),
    (re.compile(r"\bphase 0\b", re.IGNORECASE), "phase 0"),
    (re.compile(r"\bPart C\b"), "Part C's re-entry"),
    (re.compile(r"\bold dataset\b", re.IGNORECASE), "the old dataset"),
    (re.compile(r"\bthe review'?s?\b", re.IGNORECASE), "the review"),
    (re.compile(r"\bthe doc'?s?\b", re.IGNORECASE), "the doc"),
    (
        re.compile(r"\b(?:step\s+\w+|earlier|previous|old)\s+table\b", re.IGNORECASE),
        "a table of the work's, not the book's",
    ),
    (IMPRESSION, "an impression ('seemed')"),
)
"""What a field of prose may not name as a source (A1, "Text"). A second scan only (revision 4,
R4-2): every status's requirement is met by structured fields, never by prose, so a phrase this
list misses still satisfies nothing. A review's round is no source; a blind round's reading and
a planning document's section ('10-30-26.md round 4') are the record's (R5-9)."""

_N = r"[0-9½¼¾⅛][0-9.½¼¾⅛/]*"
SPREAD = re.compile(
    rf"±\s*{_N}|{_N}\s*(?:[^\W\d_]+[/^]?[^\W\d_]*\s*)?(?:–|-|to)\s*{_N}"
    rf"|\bwithin\s+(?:about\s+)?{_N}"
)
"""A spread of the reading's own (revision 5, R5-7, r4-8): a ± ('±½ in'), a band of numbers
('8.3–10.2 px/in', '9.25 to 9.5 in') or its reach ('both readers within ½ in')."""

NONE_MEASURED = re.compile(
    r"\b(?:not measured|unmeasured|none measured|not recorded|not to scale|read once|scaled once"
    r"|one reading|a single reading)\b",
    re.IGNORECASE,
)
"""Why none was measured, among words of its own (at least ``SPREAD_WORDS`` in all): 'read once,
on the printed 5'', 'not to scale: a perspective', 'not measured: on one scale' (R5-7, r4-8)."""

SPREAD_WORDS = 4
"""The fewest words a spread saying why none was measured gives, its reason among them."""


def _says_spread(text: str) -> bool:
    """A scaled point's ``spread`` is a spread of its own (``SPREAD``), or says why none was
    measured and how it was read (``NONE_MEASURED``): never words that only name a scale ('the
    plan's two scales'), a table or a decision (r4-8: 'no spread recorded', 'as the earlier
    table read it')."""
    said = NONE_MEASURED.search(text) and len(text.split()) >= SPREAD_WORDS
    return bool(SPREAD.search(text) or said)


ENGINE_RESULT = re.compile(
    r"\bas v2 traces it\b|\bv[12] (?:traces|finds|gives|works out)\b|\bthe engine'?s\b"
    r"|\bthe engine (?:traces|finds|gives|works out)\b",
    re.IGNORECASE,
)
"""A reason that cites an engine's result (c2-5: "as v2 traces it", "the engine's"): an engine
result is never a design's input, so a source resting on one is refused in reference mode."""


def resolves(d: Design, ref: str) -> bool:
    """Whether a reference names a sourced thing of the design (c2-7): a key of its sources table,
    a datum, or a path to a value, a position, a face or a constant (``constants.<key>``)."""
    from kilndesigner.design2.derive import NotGivenError, Resolver

    if ref in d.sources or ref in d.datums:
        return True
    try:
        Resolver(d).find(ref)
    except NotGivenError, ValueError:
        return False
    return True


def against(s: dict[str, Any]) -> list[str]:
    """A source's ``against``: the references it is scaled on, one or several."""
    ref = s.get("against")
    if ref is None:
        return []
    return [str(x) for x in ref] if isinstance(ref, list) else [str(ref)]  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]


LEDGER_REF = re.compile(r"^[a-z][a-z0-9-]*#[1-9][0-9]*$")
"""A fact ledger's row as evidence names it (``kitade-tojilo#17``): the audit checks it is a row
of the record."""


def own_ledger(d: Design) -> str | None:
    """The kiln's own fact ledger, by the rows its values cite most (``kitade-tojilo``)."""
    counts: dict[str, int] = {}
    for node in nodes(d):
        for row in getattr(node.value, "ledger", None) or []:
            if isinstance(row, str) and "#" in row:
                kiln = row.partition("#")[0]
                counts[kiln] = counts.get(kiln, 0) + 1
    return max(counts, key=lambda k: counts[k]) if counts else None


def evidence_problems(d: Design, path: str, evidence: list[str]) -> list[str]:
    """An inference's evidence, each item resolving (R4-2, r3-16): a part, a path to a value, a
    position, a face or a constant of the design, a datum, a key of the sources table, or a fact
    ledger's row (``<kiln>#<n>``, which the audit checks against the record). Never the value
    itself or its own part's source (which says the part is there, not what it is), and never
    another kiln's row (R5-7, r4-8: Bidai's and Kitade's chambers' holds on their own sources,
    tamba#15 as the car's plan's evidence)."""
    out: list[str] = []
    head = re.split(r"[.\[#]", path, maxsplit=1)[0]
    mine = own_ledger(d) if any(LEDGER_REF.match(r) for r in evidence) else None
    for ref in evidence:
        if ref == path or ref == f"{head}.source":
            out.append(
                f"{path} is inferred from {ref!r}, its own {'value' if ref == path else 'part'}'s "
                "source: an inference rests on what it isn't (R5-7)"
            )
            continue
        if LEDGER_REF.match(ref):
            if mine is not None and ref.partition("#")[0] != mine:
                out.append(
                    f"{path} is inferred from {ref}, another kiln's row: a fact printed for "
                    "another kiln is borrowed, never this kiln's evidence (R5-7)"
                )
            continue
        if ref in d.parts or resolves(d, ref):
            continue
        out.append(
            f"{path} is inferred from {ref[:60]!r}, which names nothing of the design: give a "
            "path, a datum, a key of the sources table or a ledger row it rests on"
        )
    return out


def basis_of_derivation(d: Design, v: Valued[Any]) -> bool:
    """Whether an assumed derivation has a structured basis (R4-2): one of its constants rests on
    a rule, a borrowed value or the owner's answer. A derivation's ``rule`` is words for people,
    never a basis."""
    if v.derive is None:
        return False
    for c in v.derive.inputs.values():
        if isinstance(c, Constant):
            s = effective(d, c)
            if s.get("rule") is not None or s.get("owner") is not None:
                return True
            if s.get("borrowed") is not None and not links(d, s["borrowed"]):
                return True
    return False


RULE_FIELDS = ("page", "figure", "words", "condition", "least", "most", "nominal")


def rule_of(d: Design, rule: Rule) -> dict[str, Any]:
    """A rule as it stands: its table entry's page, words, condition and range (by its key) or
    its own, inline, with how this kiln meets it (``meets``) and what its condition is checked
    against (``on``)."""
    entry = d.rules.get(rule.key) if rule.key is not None else None
    held = entry if entry is not None else rule
    out: dict[str, Any] = {f: getattr(held, f) for f in RULE_FIELDS}
    out["meets"] = rule.meets
    out["on"] = rule.on
    return out


def value_spans(words: str, condition: str | None) -> list[rules.Span]:
    """The ranges and limits a rule's words print for its value: every one they print but those
    its condition restates (p.296's 'with a span of 4 to 8ft' is the condition's, its '4 to 6in.
    per foot of span' the value's)."""
    held = {s.ends() for s in rules.spans(condition or "")}
    return [s for s in rules.spans(words) if s.ends() not in held]


def entry_problems(where: str, r: dict[str, Any]) -> list[str]:
    """A rule's range and point as data (revision 5, R5-1): its least, its most and its nominal
    each a number its words print, in any of the book's wordings (``rules.py``); where its words
    print a range or a limit for the value (one its condition doesn't restate), the rule gives it,
    as printed, end for end; and a nominal only where the words print it as a point of its own,
    never a range's end."""
    words = r.get("words")
    if not isinstance(words, str):
        return []
    out: list[str] = []
    for end in ("least", "most", "nominal"):
        text = r.get(end)
        if text is not None and not rules.prints_number(words, str(text)):
            out.append(
                f"{where} gives its {end} as {text}, which its words don't print: a rule's range "
                "and its point are numbers its words give, as printed (R5-1)"
            )
    nominal = r.get("nominal")
    printed = nominal is not None and rules.prints_number(words, str(nominal))
    if printed and not rules.prints_point(words, str(nominal)):
        out.append(
            f"{where} gives a nominal ({nominal}) its words print only as a range's end: a "
            "nominal is a point the words print of its own, never an end chosen (R5-1)"
        )
    spans = value_spans(words, r.get("condition"))
    lo, hi = r.get("least"), r.get("most")
    if spans and lo is None and hi is None:
        shown = ", ".join(_shown_span(s) for s in spans)
        out.append(
            f"{where} prints a range in its words ({shown}): give it (least, most), so a value "
            "resting on it is the band (R4-1, R5-1)"
        )
    elif lo is not None or hi is not None:
        want = (_magnitude(lo), _magnitude(hi))
        if not any(_same_ends(s.ends(), want) for s in spans):
            out.append(
                f"{where}'s range ({lo or ''}–{hi or ''}) isn't a range its words print for the "
                "value (one its condition doesn't restate): give the range as printed, end for "
                "end, an end open where the words leave it open (R5-1)"
            )
    return out


def _shown_span(s: rules.Span) -> str:
    lo, hi = s.ends()
    return f"{'' if lo is None else f'{lo:g}'}–{'' if hi is None else f'{hi:g}'}"


def _magnitude(text: object) -> float | None:
    if text is None:
        return None
    found = rules.magnitudes(str(text))
    return found[0] if found else None


def _same_ends(a: tuple[float | None, float | None], b: tuple[float | None, float | None]) -> bool:
    def same(x: float | None, y: float | None) -> bool:
        if x is None or y is None:
            return x is None and y is None
        return abs(x - y) <= 1e-6 * max(1.0, abs(y))

    return same(a[0], b[0]) and same(a[1], b[1])


def prints_range(words: str) -> bool:
    """Whether a rule's words print a range or a limit, in any of the book's wordings, a figure's,
    a table's or a page's number aside (``rules.spans``)."""
    return rules.prints_range(words)


def prints_point(words: str, text: str) -> bool:
    """Whether a rule's words print a point, its nominal (R4-1, R5-1): each number the point is
    written with is one the words print as a point of its own, a figure's, a table's or a page's
    number aside, never a range's end. p.296's 'a rise of 4 to 6in. per foot' prints no 5 in/ft,
    and its 6 is the range's top: the middle or an end of a printed range is a choice."""
    return rules.prints_point(words, text)


STRUCTURE = frozenset(
    {*Source.model_fields, *Valued.model_fields, *Sourced.model_fields, *Reading.model_fields}
    | {"readings", "derive", "inputs", "field_sources", "parts", "datums", "variants", "sources"}
)
"""The record's own machinery, whose names aren't terms of the kiln: a source's and a value's
fields and the design's tables."""

_TERM = re.compile(r"[a-z]{4,}")

DIMENSION_WORDS: dict[str, tuple[str, ...]] = {
    "width": ("wide",),
    "length": ("long",),
    "height": ("high", "tall"),
    "thickness": ("thick",),
    "depth": ("deep",),
    "diameter": ("across", "round"),
    "rise": ("rise", "rises"),
    "spans": ("span", "spanning"),
}
"""The book's words for the format's dimensions: a value of a field so named uses them ('a box as
wide as its shelf' gives a width)."""


def _terms(text: str) -> set[str]:
    found = {t for t in _TERM.findall(text.lower()) if t not in STRUCTURE}
    return found | {w for t in found for w in DIMENSION_WORDS.get(t, ())}


def _shares_a_term(terms: set[str], words: set[str]) -> bool:
    for t in terms:
        stem = t[: max(4, len(t) - 2)]
        if any(w.startswith(stem) or t.startswith(w[: max(4, len(w) - 2)]) for w in words):
            return True
    return False


def _uses(d: Design, path: str, v: BaseModel, parent: BaseModel | None) -> set[str]:
    """The terms a citing record uses (R5-1): its path's names, its own words (a word value's),
    and its holder's words and word values (a layer's material beside its library, a part's
    restraint beside its source, a book name's words); a block of the sources table, the terms of
    the records that cite it."""
    found = _terms(" ".join(re.split(r"[.\[\]#_-]", path)))
    found |= _model_words(v)
    if parent is not None:
        found |= _model_words(parent)
        if isinstance(parent, FieldSourced) and isinstance(parent.field_sources, dict):
            key = path.rsplit(".", 1)[-1]
            found |= _terms(str(getattr(parent, key, None) or ""))
    if path.startswith("sources."):
        key = path.split(".", 1)[1]
        for node in nodes(d):
            s = node.value
            if isinstance(s, Source) and s.src == key and node.path != path:
                found |= _uses(d, node.path, s, node.parent)
    return found


def _model_words(m: BaseModel) -> set[str]:
    """A model's words: its word values (as written, a reading's too), plain words and prose
    fields; never its numbers."""
    out: set[str] = set()
    if isinstance(m, Valued):
        for r in m.every() if isinstance(m, Sourced) else [m]:
            for x in (r.value, r.least, r.most):
                if isinstance(x, str):
                    out |= _terms(x)
        return out
    for name in type(m).model_fields:
        if name in STRUCTURE:
            continue
        x = getattr(m, name, None)
        if isinstance(x, str):
            out |= _terms(x)
        elif isinstance(x, list) and all(isinstance(i, str) for i in x):  # pyright: ignore[reportUnknownVariableType]
            out |= _terms(" ".join(x))  # pyright: ignore[reportUnknownArgumentType]
        elif isinstance(x, Sourced) and not x.open:
            taken = x.taken  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if isinstance(taken.value, str):  # pyright: ignore[reportUnknownMemberType]
                out |= _terms(taken.value)  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
    return out


def _condition_met(d: Design, path: str, r: dict[str, Any]) -> list[str]:
    """A rule's condition checked against the kiln's features it names (``on``, R5-1): each part
    or path resolves, and where the condition prints a range or a limit of a quantity, each
    feature of that quantity lies within it (a feature lying wholly outside doesn't meet it)."""
    from kilndesigner.design2.derive import NotGivenError, Resolver

    out: list[str] = []
    ranges = rules.condition_spans(str(r.get("condition") or ""))
    resolver = Resolver(d)
    for ref in r.get("on") or []:
        if ref in d.parts:
            continue
        if not resolves(d, ref):
            out.append(
                f"{path}'s rule is checked against {ref!r}, which names nothing of the design: "
                "name a part or a path (on)"
            )
            continue
        try:
            q = resolver.path(ref)
            lo, hi, _ = q.bounds()
            unit = q.span().lo
        except NotGivenError, ValueError, AttributeError:
            continue
        for least, most in ranges:
            bound = least if least is not None else most
            assert bound is not None
            if bound.dimensionality != unit.dimensionality:
                continue
            if not rules.within((lo, hi), least, most):
                shown = "–".join(
                    "" if x is None else f"{float(x.magnitude):g} {x.units:~}"
                    for x in (least, most)
                )
                out.append(
                    f"{path}'s rule: its condition's {shown} isn't met by {ref}, which lies "
                    "outside it: a rule whose condition the kiln doesn't meet is no basis (R5-1)"
                )
    return out


def same_end(x: object, text: str) -> bool:
    """Whether a value's end is a rule's printed end: a cone's name, a count, a quantity in its
    unit (a ratio's 4 in/ft is its 33⅓ %)."""
    from kilndesigner.design2.derive import literal

    try:
        want = literal(text)
        if isinstance(x, str):
            got = literal(x)
        elif isinstance(x, pint.Quantity):
            got = x
        else:
            got = Q_(float(x), "")  # pyright: ignore[reportArgumentType]
        have = float(got.to(want.units).magnitude)
    except ValueError, TypeError, AttributeError, pint.errors.PintError:
        return isinstance(x, str) and x.strip() == text.strip()
    return abs(have - float(want.magnitude)) <= 1e-6 * max(1.0, abs(float(want.magnitude)))


def rule_problems(
    d: Design, path: str, rule: Rule, v: BaseModel, parent: BaseModel | None = None
) -> list[str]:
    """A rule basis, structured (revision 4, R4-1; revision 5, R5-1): its page, its words quoted
    as printed, its condition and how this kiln meets it, each given (a condition alone is no
    basis); the kiln's features its condition is checked against (``on``, asked in reference
    mode), each resolving and, where the condition prints a range of their quantity, within it;
    words that print a number, or a term the citing record uses ('it seemed about right' prints
    neither); an inline rule's range and point as its words print them (``entry_problems``, as
    the rules table's); and a value resting on a ranged rule is that band, never a point chosen
    inside it nor one at its condition's own number (p.41's 9in. wall, the condition, read back
    as the wall's thickness), its nominal only the point the rule's own words give."""
    r = rule_of(d, rule)
    out: list[str] = []
    missing = [f for f in ("page", "words", "condition") if not r.get(f)]
    if missing:
        out.append(
            f"{path}'s rule gives no {', '.join(missing)}: a rule is its page, its words quoted "
            "as printed and its condition, by key in the rules table or inline (R4-1)"
        )
    if not r.get("meets"):
        out.append(f"{path}'s rule: say how this kiln meets its condition (meets)")
    if d.mode == "reference" and not r.get("on"):
        out.append(
            f"{path}'s rule: name the kiln's features its condition is checked against (on: "
            "parts or paths, each resolving), so meeting it isn't words alone (R5-1)"
        )
    out += _condition_met(d, path, r)
    words = r.get("words")
    if isinstance(words, str):
        if rule.key is None:
            out += entry_problems(f"{path}'s rule", r)
        if not rules.every_number(words) and not _shares_a_term(
            _uses(d, path, v, parent), _terms(words)
        ):
            out.append(
                f"{path}'s rule prints no number and no term it uses: a rule's words give what "
                "the value rests on ('it seemed about right' is no rule, R5-1)"
            )
    if not isinstance(v, Valued | Constant):
        return out  # a part's, a stage's or a table's source: no value chosen on it
    if isinstance(v, Valued) and (v.derive is not None or v.same_as is not None):
        return out
    if isinstance(v, Valued) and is_word(kind_of(v)) and not is_cone(kind_of(v)):
        return out  # a word resting on the rule (a material, a profile): the range isn't its
    out += _at_condition(path, r, v)
    ranged = r.get("least") is not None or r.get("most") is not None
    if v.nominal is not None and ranged:
        out += _ranged_nominal(d, path, r, v)
    if not ranged:
        return out
    if v.value is not None:
        status = effective(d, v).get("status")
        point = v.value.magnitude if isinstance(v.value, pint.Quantity) else v.value
        if (
            status == "proposed"
            and isinstance(words, str)
            and rules.prints_number(words, f"{point}")
        ):
            return out  # the tool's proposal, a point the rule prints, the user's to keep (A5)
        out.append(
            f"{path} is a point chosen inside its rule's printed range ({r.get('least') or ''}"
            f"–{r.get('most') or ''}): a choice isn't a rule (R4-1); the value is the band"
        )
    elif not (
        (r.get("least") is None and v.least is None)
        or (r.get("least") is not None and v.least is not None and same_end(v.least, r["least"]))
    ) or not (
        (r.get("most") is None and v.most is None)
        or (r.get("most") is not None and v.most is not None and same_end(v.most, r["most"]))
    ):
        out.append(
            f"{path}'s band isn't its rule's printed range ({r.get('least') or ''}–"
            f"{r.get('most') or ''}): the value resting on a ranged rule is the band it prints, "
            "an end left open where the rule leaves it open"
        )
    return out


NOMINAL_POINTS = frozenset({"printed", "owner", "scaled", "drawing", "inferred"})
"""The statuses of a nominal's own source that give a point of its own (R4-1): the book's, the
owner's, or one read or inferred off the book; never an assumption or a proposal, which choose."""


def _ranged_nominal(
    d: Design, path: str, r: dict[str, Any], v: Valued[Any] | Constant
) -> list[str]:
    """A nominal on a value resting on a ranged rule (R5-1): the rule's own printed point, or a
    point of its own (``nominal_source``: the book's, the owner's, a reading's or an inference's
    on evidence that isn't the value itself), never an end of the rule's range, whatever its
    source says (p.296's 6 in a foot is its range's top, not a point)."""
    said = r.get("nominal")
    if said is not None and same_end(v.nominal, said):
        return []
    ends = [x for x in (r.get("least"), r.get("most")) if x is not None]
    at_end = any(same_end(v.nominal, e) for e in ends)
    own = v.nominal_source
    status = effective(d, own).get("status") if own is not None else None
    head = path.split(".", 1)[0]
    circular = own is not None and any(
        e in (path, head) or path.startswith(f"{e}.") for e in (own.evidence or [])
    )
    if own is not None and status in NOMINAL_POINTS and not at_end and not circular:
        return []
    why = (
        "an end of its rule's range"
        if at_end
        else "inferred from the value itself"
        if circular
        else "a point its rule doesn't print, with no source of its own"
    )
    return [
        f"{path}'s nominal ({v.nominal}) is {why}: a value resting on a printed range is the "
        "band, its nominal only the rule's printed point or a point of its own (R4-1, R5-1)"
    ]


def _at_condition(path: str, r: dict[str, Any], v: Valued[Any] | Constant) -> list[str]:
    """A value at its rule's condition's own number is the condition read back, never what the
    rule gives (R4-1's 'the least a limit allows', r4-2): p.41's 'an unsupported wall 9in. thick
    ... cannot be higher than 8ft' limits a 9 in wall's height; it gives no wall its 9 in."""
    from kilndesigner.design2.derive import literal

    held = rules.quantities(str(r.get("condition") or ""))
    out: list[str] = []
    for x in (v.value, v.least, v.most):
        q: object = x
        if isinstance(x, str):
            try:
                q = literal(x)
            except ValueError, pint.errors.PintError:
                continue
        if not isinstance(q, pint.Quantity):
            continue
        for c in held:
            if rules.same_quantity(q, c):
                out.append(
                    f"{path} is its rule's condition ({float(c.magnitude):g} {c.units:~}), not "
                    "what the rule gives: a "
                    "condition is what the kiln must meet, never read back as a value (the "
                    "least a limit allows is no value, R5-1); with no rule, it is not_given"
                )
                return out
    return out


def _cited_rules(d: Design) -> set[str]:
    """Every rules-table key cited anywhere in ``d`` or its variants."""
    cited = {n.value.key for n in nodes(d) if isinstance(n.value, Rule) and n.value.key is not None}

    def scan(obj: Any) -> None:
        if isinstance(obj, dict):
            rule = obj.get("rule")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if isinstance(rule, dict) and isinstance(rule.get("key"), str):  # pyright: ignore[reportUnknownMemberType]
                cited.add(rule["key"])  # pyright: ignore[reportUnknownArgumentType]
            elif isinstance(rule, str):
                cited.add(rule)
            for val in obj.values():  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                scan(val)
        elif isinstance(obj, list):
            for val in obj:  # pyright: ignore[reportUnknownVariableType]
                scan(val)

    for var in d.variants.values():
        scan(var.set)
        scan(var.add)
    return cited


def rules_table_problems(d: Design, *, check_unused: bool = True) -> list[str]:
    """Every entry of the design's rules table, as data (R5-1, ``entry_problems``): each read
    once, whether or not a value cites it. An entry defined on this design that no value or
    variant cites is refused (r5a-10)."""
    out: list[str] = []
    for key, entry in d.rules.items():
        r = {f: getattr(entry, f) for f in RULE_FIELDS}
        out += entry_problems(f"rules.{key}", r)
    if check_unused:
        cited = _cited_rules(d)
        for key in d.rules:
            if not d.inherited(f"rules.{key}") and key not in cited:
                out.append(
                    f"rules.{key} is defined, but no value cites it: drop it, or cite it (r5a-10)"
                )
    return out


def links(d: Design, lent: Any) -> list[str]:
    """Why a borrowed basis's links don't resolve (A4): the design named isn't beside this one, or
    the design was read alone. Where it is beside it, the path and the value were checked when the
    design was read (``follows.borrowed_problems``)."""
    out: list[str] = []
    for b in lent if isinstance(lent, list) else [lent]:  # pyright: ignore[reportUnknownVariableType]
        kiln = getattr(b, "kiln", "")  # pyright: ignore[reportUnknownArgumentType]
        if d.folder is None:
            out.append(f"its link to {kiln} doesn't resolve: the design was read alone")
        elif not (d.folder / f"{kiln}.yaml").is_file():
            out.append(f"its link to {kiln} doesn't resolve: no such design beside it")
    return out


def _status_problems(
    d: Design, path: str, s: dict[str, Any], v: BaseModel, parent: BaseModel | None = None
) -> list[str]:
    out: list[str] = []
    status = s.get("status")
    band = isinstance(v, Valued) and (v.least is not None or v.most is not None)
    unresolved = links(d, s["borrowed"]) if s.get("borrowed") is not None else []
    match status:
        case "printed":
            if s.get("page") is None:
                out.append(f"{path} is printed: give its page")
            if s.get("printed") is None:
                out.append(f"{path} is printed: give its words as printed (printed)")
        case "scaled":
            if s.get("page") is None or s.get("figure") is None:
                out.append(f"{path} is scaled: give its page and figure")
            if s.get("against") is None:
                out.append(f"{path} is scaled: give what it is scaled against (against)")
            for ref in against(s):
                if not resolves(d, ref):
                    out.append(
                        f"{path} is scaled against {ref[:60]!r}: name the sourced value it is "
                        "scaled on (a path to a printed dimension, a datum, a constant, or a key "
                        "of the sources table), so its status bears on the value's rank"
                    )
            spread = band or (isinstance(v, Valued) and v.derive is not None)
            said = s.get("spread")
            if not spread and said is None and isinstance(v, Valued):
                out.append(f"{path} is scaled: give its spread (a band, or spread)")
            elif not spread and isinstance(said, str) and not _says_spread(said):
                out.append(
                    f"{path} is scaled: its spread {said!r} says nothing of how it was found; "
                    "give the band, or say how the spread was found or why none was measured"
                )
        case "drawing":
            if s.get("page") is None or s.get("figure") is None:
                out.append(f"{path} is read off a drawing: give its page and figure")
            if s.get("drawn") is None:  # a reason is commentary, never what is drawn (R4-2)
                out.append(f"{path} is read off a drawing: say what is drawn (drawn)")
        case "derived":
            if isinstance(v, Valued):
                if v.derive is None:
                    out.append(f"{path} is derived: give its derivation (derive)")
            elif not path.startswith("sources."):
                out.append(
                    f"{path} is derived, but works nothing out: status derived is a derivation's "
                    "(give inferred with its evidence, or assumed with its rule)"
                )
        case "inferred":
            evidence = s.get("evidence")
            if not evidence:  # a reason is commentary, never what it rests on (R4-2)
                out.append(
                    f"{path} is inferred: give what it rests on (evidence: paths, datums, "
                    "sources keys or ledger rows)"
                )
            else:
                out += evidence_problems(d, path, [str(x) for x in evidence])
        case "assumed":
            borrowed = s.get("borrowed") is not None and not unresolved
            if not (s.get("rule") or borrowed or s.get("owner")) and not (
                isinstance(v, Valued) and basis_of_derivation(d, v)
            ):
                out.append(
                    f"{path} is assumed with no basis: give its rule (with the condition this "
                    "kiln meets), the value it borrows (by a link that resolves), or the owner's "
                    "answer; with none, it is not_given"
                    + (f" ({'; '.join(unresolved)})" if unresolved else "")
                )
                unresolved = []  # said
        case "owner":
            owner = s.get("owner")
            if owner is None:
                out.append(f"{path} is the owner's: give the answer (owner)")
            elif isinstance(owner, str) and owner not in d.answers:
                out.append(f"{path} cites the answer {owner!r}, which isn't in answers")
        case "proposed":
            if s.get("rule") is None and s.get("run") is None:
                out.append(f"{path} is proposed: give the rule or the run that proposed it")
        case _:
            pass
    if isinstance(s.get("rule"), Rule):
        out += rule_problems(d, path, s["rule"], v, parent)
    out += [f"{path} borrows a value: {why}" for why in unresolved]
    if isinstance(s.get("owner"), OwnerAnswer):
        kind = s["owner"].kind
        if kind != "instruction" and status != "owner":
            out.append(f"{path}: an owner's {kind} stands only on a value of status owner")
        out += _owner_key_problems(path, s)
    return out


def _within(path: str, about: str) -> bool:
    return path == about or path.startswith((f"{about}.", f"{about}[", f"{about}#"))


def _owner_key_problems(path: str, s: dict[str, Any]) -> list[str]:
    """An owner's answer cited by key answers for what it is about (r3-16): a source citing it
    lies within one of the parts or paths its ``about`` names, and an instruction an assumption
    rests on names them, so an unrelated instruction is no basis."""
    key, answer = s.get("owner_key"), s["owner"]
    if key is None:
        return []  # inline: the answer is the value's own
    if answer.about is not None:
        if any(_within(path, a) for a in answer.about):
            return []
        return [
            f"{path} rests on the owner's {key}, which is about {', '.join(answer.about)}, not "
            "it (r3-16)"
        ]
    if answer.kind == "instruction" and s.get("status") == "assumed":
        return [
            f"{path} is assumed on the owner's instruction {key}: say what it answers for "
            "(about), so a value it doesn't cover isn't taken for one it does (r3-16)"
        ]
    return []


def status_problems(d: Design, *, variant: bool = False) -> list[str]:
    """What each source's status lacks, on every Source node of the design."""
    out: list[str] = []
    for node in nodes(d):
        v = node.value
        if not isinstance(v, Source):
            continue
        if isinstance(v, Valued):
            if isinstance(v, Sourced) and v.readings is not None:
                continue  # each reading is a value of its own
            if v.not_given is not None:
                continue  # a gap says its kind
            if v.status is None and v.src is None:
                continue  # a plain value: the user's own (a reference design's check refuses it)
        path = node.path or "(the design)"
        if isinstance(v, Reading):
            path = f"{path}#{v.id}"
        s = effective(d, v)
        if isinstance(v, Constant) and s.get("status") is None:
            continue
        out += _status_problems(d, path, s, v, node.parent)
    return out + scale_problems(d) + rules_table_problems(d, check_unused=not variant)


def _claims(v: BaseModel) -> bool:
    """Whether a source claims a status (its own, or a cited block's): a plain value doesn't, nor
    a value not given (its kind says what is known), nor one held as readings (each claims its
    own)."""
    if not isinstance(v, Source) or (v.status is None and v.src is None):
        return False
    if isinstance(v, Valued):
        return v.not_given is None and not (isinstance(v, Sourced) and v.readings is not None)
    return True


def user_problems(d: Design) -> list[str]:
    """A1 in user mode: the source checks on every value (and every source) of a user's design
    that claims a status. An owner's value needs its answer, inline or by a key that resolves; a
    proposal its rule or its run; an assumption its basis (a rule with the condition this kiln
    meets, a borrowed value whose link resolves, or the owner's answer: a reason alone is none);
    a borrowed value its link resolving; a value claiming any other status what that status needs;
    and a claiming source's words name nothing that isn't a source of the kiln. A plain value is
    the user's own and free. Run when a user's design is read or written (``Design.problems``),
    it never refuses the design; a reference design's checks are ``reference_problems``."""
    if d.mode != "user":
        return []
    claims = [n.path for n in nodes(d) if _claims(n.value)]
    out = status_problems(d)
    for p in text_problems(d):
        where = p.split(" ", 1)[0]
        if any(where.startswith(f"{c}.") for c in claims):
            out.append(p)
    return out + input_if_problems(d)


def _chosen(d: Design, path: str) -> tuple[bool, str | None]:
    """Whether a path names a word of the design, and the word it takes (None: not yet chosen, an
    open conflict's readings or a value not given)."""
    from kilndesigner.design2.derive import NotGivenError, Resolver

    try:
        found, _, _ = Resolver(d).find(path)
    except NotGivenError, ValueError:
        return False, None
    if not isinstance(found, Valued):
        return False, None
    word: Any = found.value  # pyright: ignore[reportUnknownMemberType]
    return True, word if isinstance(word, str) else None


def _literal_words(kind: Any) -> set[str] | None:
    """A choice's closed list of words (its Literal's, through a type alias and a union, a gap
    left out), or None where its field takes no closed list."""
    kind = getattr(kind, "__value__", kind)
    if get_origin(kind) is Literal:
        return {a for a in get_args(kind) if isinstance(a, str)}
    if get_origin(kind) in (Union, UnionType):
        found = [_literal_words(a) for a in get_args(kind)]
        words = [w for w in found if w is not None]
        return set().union(*words) if words else None
    return None


def choice_words(v: Valued[Any]) -> tuple[bool, set[str]]:
    """Whether a value is a word, and the words it can take (r5a-2): its field's closed list
    where it has one, else the words the value names (its own, its readings', its candidates')."""
    kind = kind_of(v)
    closed = _literal_words(kind)
    if closed is not None:
        return True, closed
    named: list[Any] = [v.value]  # pyright: ignore[reportUnknownMemberType]
    if isinstance(v, Sourced) and v.readings is not None:
        named += [r.value for r in v.readings]  # pyright: ignore[reportUnknownMemberType]
    if v.not_given is not None:
        named += list(v.not_given.candidates or [])
    words = {x for x in named if isinstance(x, str)}
    return is_word(kind) and kind is not bool, words


def input_if_problems(d: Design) -> list[str]:
    """A5: an input that rests on a choice (``input_if``) names a word of the design, and the word
    it waits for is one that choice can take (r5a-2): one of its field's closed list, or of the
    words its value, readings or candidates name. Asked in both modes: a path or a word mistyped
    would leave the input never asked."""
    from kilndesigner.design2.derive import NotGivenError, Resolver

    out: list[str] = []
    for n in nodes(d):
        v = n.value
        if not (isinstance(v, Valued) and v.input_if is not None):
            continue
        path, equals = v.input_if.path, v.input_if.equals
        try:
            found, _, _ = Resolver(d).find(path)
        except NotGivenError, ValueError:
            found = None
        if not isinstance(found, Valued):
            out.append(f"{n.path}: its input rests on {path}, which isn't a value")
            continue
        word, words = choice_words(found)  # pyright: ignore[reportUnknownArgumentType]
        if not word:
            out.append(f"{n.path}: its input rests on {path}, which isn't a word")
        elif equals not in words:
            out.append(
                f"{n.path}: its input rests on {path} being {equals!r}, which isn't one of the "
                f"words it can take ({', '.join(sorted(words)) or 'none named'})"
            )
    return out


def inputs_asked(d: Design) -> list[str]:
    """The required inputs a user is asked for (A5): each ``input: required`` whose choice
    (``input_if``) is made and is its word; one resting on a choice not yet made isn't asked until
    it is, so a user gives the price of the gas they burn and no other."""
    out: list[str] = []
    for n in nodes(d):
        v = n.value
        if not isinstance(v, Valued) or v.input != "required":
            continue
        if v.input_if is None or _chosen(d, v.input_if.path)[1] == v.input_if.equals:
            out.append(n.path)
    return out


def figure_scales(d: Design) -> dict[str, list[str]]:
    """The figures whose scale the design holds (B0.13): each figure, and the constants scaled off
    it (``constants.<key>``)."""
    out: dict[str, list[str]] = {}
    for key, c in d.constants.items():
        s = effective(d, c)
        if s.get("status") == "scaled" and s.get("figure") is not None:
            out.setdefault(str(s["figure"]), []).append(f"constants.{key}")
    return out


def scale_problems(d: Design) -> list[str]:
    """Where the design holds a figure's scale (a constant scaled off it, B0.13, c1-15), every
    value scaled off that figure is derived from it, so the values scaled off one figure move
    together, never as independent bands."""
    scales = figure_scales(d)
    if not scales:
        return []
    out: list[str] = []
    for node in nodes(d):
        v = node.value
        if not isinstance(v, Valued) or (isinstance(v, Sourced) and v.readings is not None):
            continue
        s = effective(d, v)
        figure = s.get("figure")
        if s.get("status") != "scaled" or figure is None or str(figure) not in scales:
            continue
        keys = scales[str(figure)]
        inputs = {x for x in (v.derive.inputs.values() if v.derive else []) if isinstance(x, str)}
        if not inputs & set(keys):
            path = node.path + (f"#{v.id}" if isinstance(v, Reading) else "")
            out.append(
                f"{path} is scaled off {figure}, whose scale is {keys[0]}: derive it from that "
                "scale, so the values scaled off one figure move together"
            )
    return out


_PROSE_FIELDS: dict[type[BaseModel], tuple[str, ...]] = {}
"""Each model class's fields of prose, read off its schema once a class."""


def _prose_fields(cls: type[BaseModel]) -> tuple[str, ...]:
    found = _PROSE_FIELDS.get(cls)
    if found is None:
        found = _PROSE_FIELDS[cls] = tuple(
            name
            for name, info in cls.model_fields.items()
            if is_prose(info.annotation) or any(m is PROSE for m in info.metadata)
        )
    return found


def text_problems(d: Design) -> list[str]:
    """Every field of prose that names what isn't a source of the kiln."""
    out: list[str] = []
    for node in nodes(d):
        v = node.value
        if isinstance(v, Confirm):
            continue  # a check's text names where the check is kept, a path among them (A8)
        for name in _prose_fields(type(v)):
            text = getattr(v, name)
            if not isinstance(text, str):
                continue
            where = f"{node.path}.{name}" if node.path else name
            for pattern, what in NOT_A_SOURCE:
                if pattern is IMPRESSION and (
                    (isinstance(v, Question) and name == "ask")
                    or (name == "printed" and _is_quoted(text))
                ):
                    continue  # the book's quoted words, or what a question asks, name no source
                if pattern.search(text):
                    out.append(f"{where} names {what} as a source: {text[:70]!r}")
                    break
            if isinstance(v, Source) and ENGINE_RESULT.search(text):
                out.append(
                    f"{where} cites an engine's result: {text[:70]!r}; an engine result is never "
                    "a design's input (c2-5)"
                )
    return out


def _holds(model: BaseModel, cond: str) -> bool:
    """Whether one ``when`` condition holds on a model: ``has:f`` (f given; ``has:f|g``, either),
    ``f=a|b``, ``f!=a``, and any of them negated by a leading ``!``; ``f`` may name a field of a
    field (``pattern.type``: an opening's pattern's kind, final-fixes item 17)."""
    if cond.startswith("!"):
        return not _holds(model, cond[1:])
    if cond.startswith("has:"):
        return any(getattr(model, f, None) is not None for f in cond[4:].split("|"))
    negate = "!=" in cond
    name, _, want = cond.partition("!=" if negate else "=")
    x: Any = model
    for part in name.split("."):
        x = getattr(x, part, None)
    found: list[Any] = [x]
    if isinstance(x, Sourced):  # an open conflict: the condition holds where any reading's does
        found = [y.value for y in x.every()] if x.open else [x.taken.value]  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    hit = any((None if y is None else str(y)) in want.split("|") for y in found)
    return (not hit) if negate else hit


def addressed_problems(d: Design) -> list[str]:
    """Every field a consumer reads, on every model present, addressed: a value, or not_given (A3).
    The fields come from the schema's metadata (``values.addressed``), never from a list: a field's
    ``when`` limits where it applies, and its ``group`` names fields one of which addresses it."""
    out: list[str] = []
    for node in nodes(d):
        model = node.value
        groups: dict[str, list[str]] = {}
        for name, info in type(model).model_fields.items():
            extra = info.json_schema_extra
            if not isinstance(extra, dict) or extra.get("reference") != "addressed":
                continue
            when = extra.get("when")
            if isinstance(when, str) and not all(_holds(model, c) for c in when.split("&")):
                continue
            group = extra.get("group")
            groups.setdefault(str(group) if group else name, []).append(name)
        for names in groups.values():
            if all(getattr(model, n) is None for n in names):
                where = node.path or "the design"
                alias = [type(model).model_fields[n].alias or n for n in names]
                out.append(
                    f"{where}: address {' or '.join(alias)} (a value, or not_given where the book "
                    "doesn't give it)"
                )
    return out


def _lengths(d: Design) -> list[tuple[str, Sourced[Any], Takes, Axis | None]]:
    """Every length value of the design with the kind its field's type declares
    (``values.Takes``) and the frame axis it runs along (``values.Runs``; a position's distance,
    its position's axis): found by the types, never from a list of fields."""
    from kilndesigner.design2.derive import axis_of, size_axis

    owners = {id(n.value): (n.field, n.parent) for n in nodes(d)}
    out: list[tuple[str, Sourced[Any], Takes, Axis | None]] = []
    for node in nodes(d):
        v, parent = node.value, node.parent
        if not isinstance(v, Sourced) or parent is None:
            continue
        info = type(parent).model_fields.get(node.field)
        kind = field_type(info) if info is not None else None
        takes = takes_of(kind)
        if takes is None:
            continue
        axis: Axis | None = None
        if isinstance(parent, Offset):
            field, holder = owners.get(id(parent), ("", None))
            with contextlib.suppress(ValueError):  # a position that doesn't say its axis
                axis = axis_of(field, holder)
        else:
            axis = size_axis(d, _head(node.path), runs_of(kind), parent)
        out.append((node.path, v, takes, axis))
    return out


def _head(path: str) -> str:
    """A path's first name: the part (or datum, or field of the design) it starts at."""
    return re.split(r"[.\[#]", path, maxsplit=1)[0]


def qualifier_problems(d: Design) -> list[str]:
    """Every qualifier a value's type asks, stated in reference mode (A2, B0.11), found by the
    types: a value whose type takes ``faces`` says them (``not-stated`` is a statement), a size its
    faces or its ends; a size naming its ends names each end of the way it runs (an end left out
    would be its inner face by default)."""
    from kilndesigner.design2.derive import end_faces

    out: list[str] = []
    for path, v, takes, axis in _lengths(d):
        if not takes.faces:
            continue
        for r in v.every():
            if r.not_given is not None or r.solve is not None:
                continue
            where = path + (f"#{r.id}" if isinstance(r, Reading) else "")
            if r.ends is not None:
                left = [e for e in end_faces(axis) if e not in r.ends] if axis is not None else []
                if left:
                    out.append(
                        f"{where}: name what its {' and '.join(left)} end is measured to (ends), "
                        "as each end is"
                    )
            elif r.faces is None:
                said = "faces, or its ends" if takes.ends else "faces"
                out.append(
                    f"{where}: say which faces it runs between ({said}; not-stated where the book "
                    "doesn't)"
                )
    return out


def series_problems(d: Design) -> list[str]:
    """Reference mode asks each cone its series (c3-15), found by its kind (``values.Cone``):
    Orton, Seger, or not stated, never taken as Orton by default ("Seger Cone 10" stays Seger). A
    cone not given, or the tool's to find, isn't asked."""
    out: list[str] = []
    for node in nodes(d):
        v = node.value
        if not isinstance(v, Sourced) or not is_cone(kind_of(v)):
            continue
        for r in v.every():
            if r.not_given is None and r.solve is None and r.series is None:
                where = node.path + (f"#{r.id}" if isinstance(r, Reading) else "")
                out.append(f"{where}: say the cone's series (series: orton, seger or not-stated)")
    return out


def measured_problems(d: Design) -> list[str]:
    """Where the kiln climbs or a floor slopes, reference mode asks ``measured`` of every length
    along x whose type takes a measure the slope changes (along the slope or the floor, not
    stated: a size, a size within its host, a pitch, a gap, a distance; A2): level, along the
    slope, or not stated, so a length read along the climb is never taken as level. Found by each
    field's type and the way it runs, never from a list of fields."""
    from kilndesigner.design2.provenance import sloping

    if d.climb is None and not sloping(d):
        return []
    out: list[str] = []
    for path, v, takes, axis in _lengths(d):
        if axis != "x" or not takes.measured - {"level", "plumb"}:
            continue
        ways = [y for y in v.every() if y.not_given is None and y.solve is None]
        if ways and all(y.measured is None for y in ways):
            out.append(
                f"{path}: the kiln climbs or a floor slopes: say how the length along x is "
                "measured (measured: level, along-slope or not-stated)"
            )
    return out


COPY_BASIS = frozenset({"assumed", "inferred", "printed", "drawing", "owner"})
"""A copy's own source's statuses (A4): taken as its base by an assumption with its basis or an
inference, printed where the book says they are the same, drawn the same, or the owner's."""


def copy_problems(d: Design) -> list[str]:
    """Reference mode asks each copy (``like``) to state its basis: its own source says why it is
    taken as the part it is like, and every value it takes rests on that source too (A4, r2-5)."""
    out: list[str] = []
    for name, part in d.parts.items():
        if part.like is None:
            continue
        status = effective(d, part.source).get("status") if part.source is not None else None
        if status not in COPY_BASIS:
            said = f"its source is {status}" if status is not None else "it gives no source"
            out.append(
                f"{name} is like {part.like}, but {said}: state why it is taken as {part.like} "
                "(assumed with its basis, inferred, printed where the book says they are the "
                "same, drawn the same, or the owner's)"
            )
    return out


__all__ = [
    "COPY_BASIS",
    "ENGINE_RESULT",
    "NOT_A_SOURCE",
    "addressed_problems",
    "against",
    "copy_problems",
    "figure_scales",
    "links",
    "measured_problems",
    "qualifier_problems",
    "resolves",
    "scale_problems",
    "series_problems",
    "status_problems",
    "text_problems",
    "user_problems",
]
