"""A rule of thumb's printed words read as data (revision 5, R5-1).

A rules entry states its range (``least``, ``most``) and its point (``nominal``) as text; each must
be a number its printed words give, so the table can't narrow a range, choose its middle or add a
point the book doesn't print. The words are read in the book's typography, every wording Olsen
uses:

- a number as printed: ``9in.``, ``9½in.``, ``1-½``, ``2.44m``, ``1 1/2``, a spelled-out ``six``
  or ``twenty-five``;
- a range: ``4 to 6in.``, ``7in. (18cm) to 9in. (23cm)``, ``7in.-9in.``, ``from 7 to 9in.``,
  ``between 7 and 9in.``, ``7in. or 9in.`` (and a list ``4½, 6¾ or 9in.``), ``six to eight``,
  ``cone 9-10``;
- a limit, a range open at one end: ``up to 6in.``, ``no more than``, ``not exceed``, ``cannot be
  higher than 8ft``, ``at least``, ``minimum of``, ``9in. and over``, ``or more``.

A figure's, a table's or a page's number is no number of the rule (``Fig. 1-11``, ``p.25``), nor
is the metric restatement in brackets beside a printed number (``(18cm)``, ``(1 in 3 to 1 in
2)``), which repeats it; an editor's square brackets keep their words (``[5] to 6in.``)."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import pint

from kilndesigner.units import Q_

FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅛": 0.125, "⅓": 1 / 3, "⅔": 2 / 3}

_ONES = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
}
_TEENS = {
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}
_TENS = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}
SPELLED = {**_ONES, **_TEENS, **_TENS, "hundred": 100}
"""The numbers the book spells out ('six to eight door segments')."""

_FRAC_UNIT = {"half": 0.5, "quarter": 0.25, "third": 1 / 3, "fourth": 0.25, "eighth": 0.125}
_FRAC_NUM = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
_FRAC_DEN = {"thirds": 3, "quarters": 4, "fourths": 4, "eighths": 8}

_FRACTION = "[" + "".join(FRACTIONS) + "]"
_WORDS = "|".join(sorted(SPELLED, key=len, reverse=True))
_TENS_RE = "|".join(_TENS)
_ONES_RE = "|".join(_ONES)
_UNIT_RE = "|".join(_FRAC_UNIT)
_NUM_RE = "|".join(_FRAC_NUM)
_DEN_RE = "|".join(_FRAC_DEN)
_MIXED_WHOLE = (
    rf"(?:(?<![\w.])(?P<m_whole>\d+(?:\.\d+)?)"
    rf"|\b(?P<m_tens>{_TENS_RE})[- ](?P<m_ones>{_ONES_RE})"
    rf"|\b(?P<m_word>{_WORDS}))"
)
_MIXED_FRAC = (
    rf"(?:(?:a|one)[- ](?P<m_unit>{_UNIT_RE})"
    rf"|(?P<m_num>{_NUM_RE})[- ](?P<m_den>{_DEN_RE}))\b(?!-)"
)
_COMPOUND_FRAC = (
    rf"\b(?:one[- ](?P<c_unit>{_UNIT_RE})"
    rf"|a[- ](?P<a_unit>half|quarter|fourth|eighth)"
    rf"|a\s+(?P<a_third>third)(?=\s+of\b)"
    rf"|(?P<c_num>{_NUM_RE})[- ](?P<c_den>{_DEN_RE}))\b(?!-)"
)
_NUMBER = re.compile(
    rf"{_MIXED_WHOLE}\s+and\s+{_MIXED_FRAC}"
    rf"|{_COMPOUND_FRAC}"
    rf"|(?<![\w.])(?P<whole>\d+(?:\.\d+)?)"
    rf"(?:\s*-?\s*(?P<frac>{_FRACTION})|\s+(?P<n>\d)/(?P<d>\d\d?)(?!\d))?"
    rf"|(?P<alone>{_FRACTION})"
    rf"|\b(?P<tens>{_TENS_RE})[- ](?P<ones>{_ONES_RE})\b"
    rf"|\b(?P<word>{_WORDS})\b",
    re.IGNORECASE,
)

HALF_WORDS = {"half": 0.5}
"""Contextual bare 'half' ('half the space allotted') that only ``every_number`` reads (not a
standalone range bound in ``numbers``; explicit compound and mixed fractions live in ``_NUMBER``)."""  # noqa: E501
_HALF = re.compile(
    r"\bhalf\b(?!-)(?=\s+(?:the|of|a|an|that|this|its|their|in(?:ch(?:es)?)?|ft|feet|foot|hour|day)\b)",
    re.IGNORECASE,
)

_FIGURES = re.compile(
    r"\[?(?:Fig(?:ure)?s?|Tables?|Plates?)\.?\]?\s*\d+(?:-\d+)?[A-Z]?", re.IGNORECASE
)
_PAGES = re.compile(r"\bpp?\.\s*\d+(?:\s*[–-]\s*\d+)?")
_PAREN = re.compile(r"\(([^()]*)\)")
_RESTATEMENT = re.compile(
    r"^(?:[\s\d.,½¼¾⅛⅓⅔/x×–-]|in\b|inch(?:es)?\b|ft\b|feet\b|foot\b|cm\b|mm\b|m\b|kg\b|lb\b"
    r"|°\s*[cf]\b|%|to\b|per\b|and\b|or\b|cu\b|sq\b)*$",
    re.IGNORECASE,
)
"""A bracket's words that only restate a number beside it, in other units or as a ratio:
'(18cm)', '(23 to 25cm)', '(1 in 3 to 1 in 2)', '(2)'."""

UNIT = (
    r"(?:cubic\s+f(?:ee|oo)t\b|square\s+f(?:ee|oo)t\b|cu\.?\s*ft\b\.?|sq\.?\s*ft\b\.?"
    r"|in(?:ches|ch)?\b\.?(?:\s+(?:per|a|an|each)\s+f(?:oo|ee)t\b)?|ft\b\.?|feet\b|foot\b"
    r"|cm\b|mm\b|m\b|°\s*[CF]\b|deg(?:rees)?\b\s*[CF]?\b|%|percent\b|\"|')?"
)
"""What may follow a printed number as its unit."""

_TO = re.compile(rf"^\s*{UNIT}\s*(?:to|through|–|—|-)\s*$", re.IGNORECASE)
_AND = re.compile(rf"^\s*{UNIT}\s*and\s*$", re.IGNORECASE)
_OR = re.compile(rf"^\s*{UNIT}\s*(?:,|,?\s*or)\s*$", re.IGNORECASE)
_MOST_BEFORE = re.compile(
    r"(?:\bup\s+to|\bno\s+more\s+than|\bnot\s+more\s+than|\bat\s+most|\bno\s+(?:higher|greater"
    r"|larger|longer|wider|taller|thicker|deeper)\s+than|\b(?:not|never|cannot|can't|must\s+not"
    r"|should\s+not|shouldn't)\s+(?:be\s+)?(?:exceed|higher\s+than|more\s+than|greater\s+than"
    r"|larger\s+than|longer\s+than|wider\s+than|taller\s+than|thicker\s+than|deeper\s+than)"
    r"|\bmaximum(?:\s+of)?|(?<!\bno\s)(?<!\bnot\s)\bless\s+than)\s*$",
    re.IGNORECASE,
)
_LEAST_BEFORE = re.compile(
    r"(?:\bat\s+least|\bno\s+less\s+than|\bnot\s+less\s+than|\bminimum(?:\s+of)?"
    r"|(?<!\bno\s)(?<!\bnot\s)\b(?:more|greater)\s+than)\s*$",
    re.IGNORECASE,
)
_LEAST_AFTER = re.compile(
    rf"^\s*{UNIT}\s*(?:\([^)]*\)\s*)?(?:or\s+more|or\s+over|and\s+over|and\s+up|or\s+higher"
    r"|or\s+greater|minimum|at\s+least)\b",
    re.IGNORECASE,
)
_MOST_AFTER = re.compile(
    rf"^\s*{UNIT}\s*(?:\([^)]*\)\s*)?(?:or\s+less|or\s+under|and\s+under|maximum|at\s+most)\b",
    re.IGNORECASE,
)

UNITS: dict[str, str] = {
    "in": "inch",
    "inch": "inch",
    "inches": "inch",
    '"': "inch",
    "ft": "foot",
    "feet": "foot",
    "foot": "foot",
    "'": "foot",
    "cm": "centimeter",
    "mm": "millimeter",
    "m": "meter",
    "%": "percent",
    "percent": "percent",
    "°f": "degF",
    "°c": "degC",
    "degf": "degF",
    "degc": "degC",
    "cuft": "foot ** 3",
    "cubicfeet": "foot ** 3",
    "cubicfoot": "foot ** 3",
    "sqft": "foot ** 2",
    "squarefeet": "foot ** 2",
    "squarefoot": "foot ** 2",
    "inperfoot": "inch / foot",
    "inchperfoot": "inch / foot",
    "inchesperfoot": "inch / foot",
    "inafoot": "inch / foot",
    "inchesafoot": "inch / foot",
}
"""A printed unit's spelling (lower case, spaces and stops dropped) as the registry writes it."""

_UNIT_AT = re.compile(rf"^\s*({UNIT})", re.IGNORECASE)


@dataclass(frozen=True)
class Printed:
    """A number the words print: its value, its text as printed, the unit printed after it (the
    registry's spelling, or None), and where it stands in the words."""

    value: float
    text: str
    unit: str | None
    start: int
    end: int


@dataclass(frozen=True)
class Span:
    """A range or a limit the words print: its least and its most, either open (None)."""

    least: Printed | None
    most: Printed | None

    def ends(self) -> tuple[float | None, float | None]:
        return (
            None if self.least is None else self.least.value,
            None if self.most is None else self.most.value,
        )


def _restated(m: re.Match[str]) -> str:
    inner = m.group(1)
    return " " if _RESTATEMENT.match(inner) else f" {inner} "


def clean(words: str) -> str:
    """The words with what isn't the rule's own number taken out: a figure's, a table's or a
    page's number, and a bracket restating a number beside it; an editor's square brackets keep
    their words."""
    text = _FIGURES.sub(" ", words)
    text = _PAGES.sub(" ", text)
    text = text.replace("[", "").replace("]", "")
    previous = None
    while previous != text:  # brackets inside brackets
        previous = text
        text = _PAREN.sub(_restated, text)
    return text


def _unit(text: str) -> str | None:
    m = _UNIT_AT.match(text)
    if m is None or not m.group(1).strip():
        return None
    key = re.sub(r"[\s.]", "", m.group(1)).lower()
    return UNITS.get(key)


def _value(m: re.Match[str]) -> float:
    if m.group("m_unit") or m.group("m_den"):
        if m.group("m_whole"):
            whole = float(m.group("m_whole"))
        elif m.group("m_tens"):
            whole = float(_TENS[m.group("m_tens").lower()] + _ONES[m.group("m_ones").lower()])
        else:
            whole = float(SPELLED[m.group("m_word").lower()])
        frac = (
            _FRAC_UNIT[m.group("m_unit").lower()]
            if m.group("m_unit")
            else _FRAC_NUM[m.group("m_num").lower()] / _FRAC_DEN[m.group("m_den").lower()]
        )
        return whole + frac
    if unit := m.group("c_unit") or m.group("a_unit") or m.group("a_third"):
        return _FRAC_UNIT[unit.lower()]
    if m.group("c_num"):
        return _FRAC_NUM[m.group("c_num").lower()] / _FRAC_DEN[m.group("c_den").lower()]
    if m.group("alone"):
        return FRACTIONS[m.group("alone")]
    if m.group("tens"):
        return float(_TENS[m.group("tens").lower()] + _ONES[m.group("ones").lower()])
    if m.group("word"):
        return float(SPELLED[m.group("word").lower()])
    value = float(m.group("whole"))
    if m.group("frac"):
        value += FRACTIONS[m.group("frac")]
    elif m.group("n"):
        value += int(m.group("n")) / int(m.group("d"))
    return value


def _read(text: str) -> list[Printed]:
    out: list[Printed] = []
    for m in _NUMBER.finditer(text):
        out.append(Printed(_value(m), m.group(0), _unit(text[m.end() :]), m.start(), m.end()))
    return out


def numbers(words: str) -> list[Printed]:
    """The numbers the rule's words print, in order: a figure's, a table's or a page's aside,
    and the metric restatements beside them."""
    return _read(clean(words))


def every_number(words: str) -> list[float]:
    """Every number the words print, the restatements beside a number among them (a rules entry
    may give the metric one), a figure's, a table's or a page's aside."""
    text = _PAGES.sub(" ", _FIGURES.sub(" ", words)).replace("[", "").replace("]", "")
    printed = _read(text)
    found = [p.value for p in printed]
    for m in _HALF.finditer(text):
        if not any(m.start() < p.end and p.start < m.end() for p in printed):
            found.append(0.5)
    return found


def spans(words: str) -> list[Span]:
    """The ranges and limits the words print, in every wording (the module's docstring); a range
    whose least is over its most is a ratio's or a list's figure, never a range."""
    text = clean(words)
    found = _read(text)
    out: list[Span] = []
    i = 0
    while i < len(found):
        a = found[i]
        before = text[: a.start]
        chain = [a]
        joined = False
        j = i
        while j + 1 < len(found):
            gap = text[found[j].end : found[j + 1].start]
            if _OR.match(gap):
                chain.append(found[j + 1])
                joined = joined or "or" in gap.lower()
                j += 1
                continue
            break
        if len(chain) > 1 and joined:  # '7in. or 9in.', '4½, 6¾ or 9in. and over'
            low = min(chain, key=lambda p: p.value)
            high = max(chain, key=lambda p: p.value)
            open_top = _LEAST_AFTER.match(text[chain[-1].end :]) is not None
            out.append(Span(low, None if open_top else high))
            i = j + 1
            continue
        ranged = False
        if i + 1 < len(found):
            b = found[i + 1]
            gap = text[a.end : b.start]
            to = _TO.match(gap) is not None
            between = _AND.match(gap) is not None and re.search(
                r"\bbetween\s*$", before, re.IGNORECASE
            )
            if (to or between) and a.value <= b.value:
                least = a if a.unit is not None or b.unit is None else _with_unit(a, b.unit)
                out.append(Span(least, b))
                ranged = True
        after = text[a.end :]
        if not ranged and _MOST_BEFORE.search(before):  # 'up to 5 to 6in.' is the range
            out.append(Span(None, a))
        if _LEAST_BEFORE.search(before) or _LEAST_AFTER.match(after):
            out.append(Span(a, None))
        elif _MOST_AFTER.match(after):
            out.append(Span(None, a))
        i += 1
    return out


def _with_unit(p: Printed, unit: str) -> Printed:
    """A range's first end, which takes the unit printed after its second ('4 to 8ft')."""
    return Printed(p.value, p.text, unit, p.start, p.end)


def prints_range(words: str) -> bool:
    """Whether a rule's words print a range or a limit, in any wording."""
    return bool(spans(words))


def points(words: str) -> list[Printed]:
    """The numbers the words print as points of their own: not an end of a range or a limit."""
    ends = {p.start for s in spans(words) for p in (s.least, s.most) if p is not None}
    return [p for p in numbers(words) if p.start not in ends]


def magnitudes(text: str) -> list[float]:
    """The numbers a rules entry's end or point is written with: '4 in/ft' is 4, '2.5' 2.5, a
    cone's '9' 9."""
    return [p.value for p in _read(text)]


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-6 * max(1.0, abs(b))


def prints_number(words: str, text: str) -> bool:
    """Whether each number a rules entry's end or point is written with is one the words print
    (its restatement beside it counting)."""
    printed = every_number(words)
    wanted = magnitudes(text)
    return bool(wanted) and all(any(_close(w, p) for p in printed) for w in wanted)


def prints_point(words: str, text: str) -> bool:
    """Whether a rule's words print a point, its nominal (R4-1, R5-1): each number the point is
    written with is one the words print as a point of its own, never only as a range's end. p.296's
    'a rise of 4 to 6in. per foot' prints no 5 in/ft, and its 6 is the range's top, not a point."""
    printed = [p.value for p in points(words)]
    wanted = magnitudes(text)
    return bool(wanted) and all(any(_close(w, p) for p in printed) for w in wanted)


def quantities(text: str) -> list[pint.Quantity]:
    """The quantities a condition prints, each with its unit (a range's first end taking the
    unit printed after its second): 'an unsupported wall 9 in thick, no higher than 8 ft' gives
    9 in and 8 ft."""
    out: list[pint.Quantity] = []
    cleaned = clean(text)
    found = _read(cleaned)
    for k, p in enumerate(found):
        unit = p.unit
        if unit is None and k + 1 < len(found) and _TO.match(cleaned[p.end : found[k + 1].start]):
            unit = found[k + 1].unit
        if unit is not None:
            out.append(Q_(p.value, unit))
    return out


def condition_spans(text: str) -> list[tuple[pint.Quantity | None, pint.Quantity | None]]:
    """The ranges and limits a condition prints, as quantities: 'spanning 4 to 8 ft' is 4–8 ft,
    'no higher than 8 ft' up to 8 ft. An end with no unit gives no quantity."""
    out: list[tuple[pint.Quantity | None, pint.Quantity | None]] = []
    for s in spans(text):
        unit = (s.most.unit if s.most is not None else None) or (
            s.least.unit if s.least is not None else None
        )
        if unit is None:
            continue
        lo = None if s.least is None else Q_(s.least.value, s.least.unit or unit)
        hi = None if s.most is None else Q_(s.most.value, s.most.unit or unit)
        out.append((lo, hi))
    return out


def same_quantity(a: pint.Quantity, b: pint.Quantity) -> bool:
    """Whether two quantities are one: of one dimension and equal in it."""
    try:
        x = float(a.to(b.units).magnitude)
    except pint.errors.PintError:
        return False
    return _close(x, float(b.magnitude))


def within(q: tuple[float, float], lo: pint.Quantity | None, hi: pint.Quantity | None) -> bool:
    """Whether a band (its least and most, in root units) can lie within a range: false only
    where it lies wholly outside it."""
    least = -math.inf if lo is None else float(lo.to_root_units().magnitude)
    most = math.inf if hi is None else float(hi.to_root_units().magnitude)
    finite = [abs(x) for x in (least, most) if math.isfinite(x)]
    tol = 1e-6 * max([1.0, *finite])
    return q[1] >= least - tol and q[0] <= most + tol


__all__ = [
    "FRACTIONS",
    "SPELLED",
    "UNITS",
    "Printed",
    "Span",
    "clean",
    "condition_spans",
    "every_number",
    "magnitudes",
    "numbers",
    "points",
    "prints_number",
    "prints_point",
    "prints_range",
    "quantities",
    "same_quantity",
    "spans",
    "within",
]
