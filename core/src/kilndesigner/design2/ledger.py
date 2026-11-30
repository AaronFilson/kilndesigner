"""The fact ledgers (revision 3, A11): the record each reference design is entered from and
audited against, read as data.

A ledger is one kiln's table of confirmed facts, ``ledgers/<group>/<kiln>.tsv`` in the record's
folder (``docs/reviews/2026-11-18-designs``): tab-separated, one fact a row (a fact read two ways
is two rows), its columns ``n fact value status source field flag note``, in every group's ledger
(revision 4 dropped the prototype groups' stale ``prototype`` and ``match`` columns: the audit
compares each row with the design by its path, r3-15).

The value column is read by the ledgers' grammar, the p2 group's check
(``phase3/ledgers/p2/tools/check.py``) with the spellings the p1 and p3 groups' conventions add:

- a point, ``<number> <unit>``: ``8 ft``, ``42 in``, ``1.05 m``, ``30 deg``, ``33 percent``;
- a band, ``<least>..<most> <unit>``, one end left out where the record gives one end alone:
  ``52..56.5 in``, ``..56 in``, ``18.. in``;
- a ratio, ``'a:b'``, the quotes optional: rise over run; a band of them, ``'a:b'..'c:d'``, one
  end left out where the record gives one end alone;
- a count, ``<n>``, or a band of counts, ``<a>..<b>`` (either end left out); ``<n> courses`` and
  ``<n> bricks`` count those;
- a plain number that isn't whole, or a band of them, a decimal or a fraction: ``0.85`` (a
  specific gravity), ``2½``, ``½..1 cone`` (a spread of half a cone to one) (R5-10);
- a cone, ``cone-<n>`` or ``cone-<a>..cone-<b>`` (the p3 group writes ``10 cone``, ``9..10 cone``);
- a band's nominal, the point the record gives it (a reading's own measure, the book's point),
  ``~<point>`` after the band, in the band's unit: ``9..10 in ~9.5``, ``'1:11'..'1:7' ~'1:8'``,
  ``2..4 ~3``, ``cone-9..cone-11 ~cone-10`` (R5-4); a design's nominal is its row's, and where
  the row gives none the design gives none;
- a word of a closed list, ``left``, ``vault``, ``covered-after-stoking``, or a part's face,
  ``chamber.front`` (the p3 group's);
- words, ``[w1, w2]``;
- a text, ``"free text"``, where the fact is words;
- ``not_given``: the book doesn't give it;
- ``-``: an extra's (a prototype value no row supports, status ``none``), no value.

Its units are a closed list (``UNITS``), each read by the package's registry: a unit the list
doesn't name is a value the reader can't read, never one it guesses (``10.30 pm`` isn't 10.3
picometres, nor ``2300 F`` 2300 farads). Its statuses are the record's, with the p2 check's three
(``STATUSES``). A row it can't read (its number, its cells, its value, its status) is reported
with the reason and kept with no value, so a citation of it is reported in turn.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pint

from kilndesigner.design2.values import cone_order
from kilndesigner.units import Q_, ureg

COLUMNS = ("n", "fact", "value", "status", "source", "field", "flag", "note")
"""A ledger's columns, every group's (the coverage groups c1 to c4 and the prototype groups p1
to p3)."""

STATUSES = frozenset(
    {
        "printed",
        "scaled",
        "drawing",
        "derived",
        "inferred",
        "assumed",
        "owner",
        "not_given",
        "assumed-no-basis",
        "v1-only",
        "none",
        "user",
        "proposed",
        "borrowed",
    }
)
"""The record's statuses; the p2 check's three: ``assumed-no-basis`` (an assumption the record
gives no basis for), ``v1-only`` (a value whose only source is the v1 design) and ``none`` (an
extra: a prototype value no row supports); and those a user's design carries, ``user``,
``proposed``, ``owner`` and ``borrowed`` (a value taken from another design, the users' designs'
ledgers, c4: a design writes it assumed, its basis the borrowed value). Any other is a status the
reader can't read."""

NOT_FACTS = frozenset({"v1-only", "none"})
"""Statuses of rows that aren't facts (the p2 check doesn't count them): nothing is asked to cite
them."""

FLAGS = frozenset({"cannot", "bends", "ambiguous", "forced", "relation", "source"})

UNITS: dict[str, str] = {
    # the p2 check's list
    "in": "inch",
    "ft": "foot",
    "yd": "yard",
    "m": "meter",
    "cm": "centimeter",
    "mm": "millimeter",
    "deg": "degree",
    "percent": "percent",
    "h": "hour",
    "min": "minute",
    "d": "day",
    "s": "second",
    "kg": "kilogram",
    "lb": "pound",
    "t": "tonne",
    "degF": "degF",
    "degC": "degC",
    "ft3": "foot ** 3",
    "m3": "meter ** 3",
    "in2": "inch ** 2",
    "ft2": "foot ** 2",
    "m2": "meter ** 2",
    "psi": "psi",
    "W": "watt",
    "kW": "kilowatt",
    "BTU": "BTU",
    "gal": "gallon",
    "L": "liter",
    "cord": "cord",
    "in/ft": "inch / foot",
    "yr": "year",
    "MJ/kg": "megajoule / kilogram",
    "BTU/h": "BTU / hour",
    # the p1 and p3 conventions' powers, as the design format writes them
    "in**2": "inch ** 2",
    "ft**2": "foot ** 2",
    "m**2": "meter ** 2",
    "in**3": "inch ** 3",
    "ft**3": "foot ** 3",
    "m**3": "meter ** 3",
    # the design format's own spellings, in the users' designs' ledgers (c4)
    "degree": "degree",
    "BTU/hr": "BTU / hour",
    "inch_H2O": "inch_H2O",
    "inH2O": "inch_H2O",
    "V": "volt",
    "A": "ampere",
    "USD": "USD",
    "USD/gallon": "USD / gallon",
    "USD/kWh": "USD / kWh",
    "USD/lb": "USD / pound",
    "lb/cord": "pound / cord",
    # a fuel's heating value and a density, and an input per volume of kiln (c3, c4)
    "BTU/gal": "BTU / gallon",
    "BTU/lb": "BTU / pound",
    "lb/ft³": "pound / foot ** 3",
    "lb/ft3": "pound / foot ** 3",
    "lb/ft**3": "pound / foot ** 3",
    "BTU/ft³/hr": "BTU / foot ** 3 / hour",
    "BTU/ft3/hr": "BTU / foot ** 3 / hour",
    "BTU/ft**3/hr": "BTU / foot ** 3 / hour",
}
"""The units a value may be written in, each the registry's spelling: a closed list, so a word
that happens to be a unit's symbol is never read as one."""

COUNTED = frozenset({"courses", "bricks"})
"""The p2 check's units that count things: ``5 courses`` is a count of courses."""

type Kind = Literal[
    "quantity", "count", "ratio", "cone", "word", "words", "text", "not_given", "extra"
]

_NUM = r"-?\d+(?:\.\d+)?"
_POINT = re.compile(rf"^({_NUM}) (\S+)$")
_BAND = re.compile(rf"^({_NUM})?\.\.({_NUM})? (\S+)$")
_ONE_RATIO = r"(?:'(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)'|(\d+(?:\.\d+)?):(\d+(?:\.\d+)?))"
_RATIO = re.compile(rf"^{_ONE_RATIO}$")
_RATIO_BAND = re.compile(rf"^{_ONE_RATIO}?\.\.{_ONE_RATIO}?$")
_COUNT = re.compile(r"^(\d+)?(\.\.)?(\d+)?$")
_CONE = re.compile(r"^cone-(\d+)(?:\.\.cone-(\d+))?$")
_CONE_NAME = re.compile(r"^(0[0-9]{1,2}|[0-9]{1,2})$")
_WORD = re.compile(r"^[a-z][a-z0-9-]*$")
_FACE = re.compile(r"^[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*$")
_WORDS = re.compile(
    r"^\[([a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)?(?:, [a-z][a-z0-9-]*(?:\.[a-z][a-z0-9-]*)?)*)\]$"
)
"""Words: closed-list words, parts, or parts' faces or members ('chimney.flue-left', R5-3)."""
_TEXT = re.compile(r'^"(.+)"$')
_FLAG_SPLIT = re.compile(r"\s*,\s*")


class LedgerError(ValueError):
    """A file that isn't a ledger (its header isn't one), or a kiln whose ledger can't be told."""


@dataclass(frozen=True)
class Value:
    """A row's value as the grammar reads it. A point is a band whose ends are one (``band``
    false); an end left out is None. Quantities are the registry's; a ratio is a dimensionless
    quantity, rise over run; a count's ends are whole numbers, a cone's ends its names ('10',
    '06')."""

    kind: Kind
    written: str
    least: pint.Quantity | int | str | None = None
    most: pint.Quantity | int | str | None = None
    band: bool = False
    places: tuple[int, int] = (0, 0)
    """The decimal places each end prints, which bound its rounding: 13.3 in holds 13.25 to
    13.35 in, where 13 in is read as printed."""
    of: str | None = None
    """What a count counts, where the row says: 'courses'."""
    words: tuple[str, ...] = ()
    """A word, the words of a list, or a text's words."""
    nominal: pint.Quantity | int | str | None = None
    """A band's nominal, its point, where the row gives one (R5-4): of the band's kind."""
    nominal_places: int = 0
    """The decimal places the nominal prints, which bound its rounding as an end's do."""


@dataclass(frozen=True)
class Row:
    """One fact: its cells as written, and its value as read (None where it can't be read,
    ``unread`` saying why)."""

    kiln: str
    n: int
    fact: str
    written: str
    status: str
    source: str
    field: str
    flags: tuple[str, ...]
    note: str
    value: Value | None = None
    unread: str | None = None

    @property
    def ref(self) -> str:
        """The row as a source cites it: 'kitade-tojilo#17'."""
        return f"{self.kiln}#{self.n}"

    @property
    def known_status(self) -> str | None:
        """Its status, where it is one the record knows."""
        return self.status if self.status in STATUSES else None

    @property
    def extra(self) -> bool:
        """Whether it is an extra, a prototype value no row of the record supports: status none
        (the p1 and p3 groups' extras took it when their match column was dropped)."""
        return self.status == "none"

    @property
    def is_fact(self) -> bool:
        """Whether it is a fact to cite: every row but the extras and the v1 design's values."""
        return self.status not in NOT_FACTS and not self.extra


@dataclass(frozen=True)
class Ledger:
    """A kiln's ledger: its rows by number, and what the reader couldn't read in it."""

    kiln: str
    path: Path | None
    columns: tuple[str, ...]
    rows: dict[int, Row]
    problems: tuple[str, ...]

    def __len__(self) -> int:
        return len(self.rows)


def _places(number: str) -> int:
    return len(number.partition(".")[2])


def _unit(unit: str) -> pint.Unit:
    spelled = UNITS.get(unit)
    if spelled is None:
        raise ValueError(f"the unit {unit!r} isn't one the ledgers' grammar lists")
    return ureg.parse_units(spelled)


def _ratio(groups: tuple[str | None, ...]) -> pint.Quantity | None:
    """One end of a ratio band, rise over run, from its four groups (quoted or not); None where
    the end is left out."""
    rise, run = (groups[0], groups[1]) if groups[0] is not None else (groups[2], groups[3])
    if rise is None or run is None:
        return None
    if float(run) == 0:
        raise ValueError("a ratio's run can't be 0")
    return Q_(float(rise) / float(run), "")


def _cones(lo: str | None, hi: str | None, written: str, *, band: bool) -> Value:
    for name in (lo, hi):
        if name is not None and not _CONE_NAME.match(name):
            raise ValueError(f"{name!r} isn't a cone's name")
    if lo is not None and hi is not None and cone_order(lo) > cone_order(hi):
        raise ValueError("the band's least cone is over its most")
    return Value("cone", written, lo, hi, band=band)


def _counted(lo: str | None, hi: str | None, of: str | None, written: str) -> Value:
    for end in (lo, hi):
        if end is not None and not re.fullmatch(r"\d+", end):
            raise ValueError("a count is a whole number")
    least = None if lo is None else int(lo)
    most = None if hi is None else int(hi)
    if least is not None and most is not None and least > most:
        raise ValueError("the band's least is over its most")
    band = least is None or most is None or least != most
    return Value("count", written, least, most, band=band, of=of)


_FRACTIONS = {"½": ".5", "¼": ".25", "¾": ".75", "⅛": ".125"}
_FRACTIONAL = re.compile(r"(\d*)([½¼¾⅛])")
_PLAIN = re.compile(rf"^({_NUM})?\.\.({_NUM})?(?: (cones?))?$|^({_NUM})(?: (cones?))?$")


def _decimal(text: str) -> str:
    """A number's fraction as a decimal: '2½' is '2.5', '½' '0.5'."""
    return _FRACTIONAL.sub(lambda m: (m.group(1) or "0") + _FRACTIONS[m.group(2)], text)


def _plain_number(v: str) -> Value | None:
    """A plain number or a band of them that isn't a count (R5-10): a decimal or a fraction,
    unitless ('0.85', a specific gravity) or of cones ('½..1 cone', a spread of half a cone to
    one), read as a number, never a cone's name."""
    m = _PLAIN.match(_decimal(v))
    if m is None:
        return None
    lo, hi, single = m.group(1), m.group(2), m.group(4)
    ends = [x for x in (lo, hi, single) if x is not None]
    if not ends or not any("." in x for x in ends):
        return None  # whole numbers: a count, or a cone's name
    if single is not None:
        q = Q_(float(single), "")
        return Value("quantity", v, q, q, places=(_places(single), _places(single)))
    least = None if lo is None else Q_(float(lo), "")
    most = None if hi is None else Q_(float(hi), "")
    if least is not None and most is not None and least.magnitude > most.magnitude:
        raise ValueError("the band's least is over its most")
    places = (_places(lo or ""), _places(hi or ""))
    return Value("quantity", v, least, most, band=True, places=places)


_NOMINAL_CONE = re.compile(r"^cone-(\d+)$")


def _with_nominal(band: Value, point: str, written: str) -> Value:
    """A band and its nominal (R5-4): the point, of the band's kind and inside it."""
    if not band.band:
        raise ValueError("a nominal is a band's point: give the band")
    nominal: pint.Quantity | int | str
    places = 0
    if band.kind == "quantity":
        number = _decimal(point)
        if not re.fullmatch(_NUM, number):
            raise ValueError(f"the nominal {point!r} isn't a number in the band's unit")
        end = band.least if band.least is not None else band.most
        assert isinstance(end, pint.Quantity)
        nominal, places = Q_(float(number), end.units), _places(number)
    elif band.kind == "ratio":
        m = _RATIO.match(point)
        q = None if m is None else _ratio(m.groups())
        if q is None:
            raise ValueError(f"the nominal {point!r} isn't a ratio 'a:b'")
        nominal = q
    elif band.kind == "count":
        if not re.fullmatch(r"\d+", point):
            raise ValueError(f"the nominal {point!r} isn't a whole number")
        nominal = int(point)
    elif band.kind == "cone":
        m = _NOMINAL_CONE.match(point)
        if m is None or not _CONE_NAME.match(m.group(1)):
            raise ValueError(f"the nominal {point!r} isn't a cone, cone-<n>")
        nominal = m.group(1)
    else:
        raise ValueError(
            f"a {band.kind} has no nominal: a nominal is a number's or a cone's band's"
        )

    def order(x: object) -> float:
        if isinstance(x, str):
            return float(cone_order(x))
        if isinstance(x, pint.Quantity):
            return float(x.magnitude)
        assert isinstance(x, int)
        return float(x)

    if (band.least is not None and order(nominal) < order(band.least)) or (
        band.most is not None and order(nominal) > order(band.most)
    ):
        raise ValueError(f"the nominal {point} lies outside its band")
    return Value(
        band.kind,
        written,
        band.least,
        band.most,
        band=True,
        places=band.places,
        of=band.of,
        nominal=nominal,
        nominal_places=places,
    )


def read_value(text: str) -> Value:
    """A value cell, read by the ledgers' grammar (the module's docstring); a value it can't read
    raises ``ValueError``, saying why."""
    v = text.strip()
    if not v:
        raise ValueError("the value is empty")
    body, tilde, point = v.partition(" ~")
    if tilde and not v.startswith('"'):  # a band's nominal (R5-4); a text's words are its own
        return _with_nominal(read_value(body), point.strip(), v)
    plain = _plain_number(v)
    if plain is not None:
        return plain
    if v == "not_given":
        return Value("not_given", v)
    if v == "-":
        return Value("extra", v)
    if m := _RATIO.match(v):
        q = _ratio(m.groups())
        return Value("ratio", v, q, q)
    if m := _RATIO_BAND.match(v):
        least, most = _ratio(m.groups()[:4]), _ratio(m.groups()[4:])
        if least is None and most is None:
            raise ValueError("a band gives its least, its most or both")
        if least is not None and most is not None and least.magnitude > most.magnitude:
            raise ValueError("the band's least is over its most")
        return Value("ratio", v, least, most, band=True)
    if (m := _COUNT.match(v)) and (m.group(1) or m.group(3)):
        lo, dots, hi = m.groups()
        if dots is None:
            return _counted(lo, lo, None, v)
        return _counted(lo, hi, None, v)
    if m := _CONE.match(v):
        lo, hi = m.group(1), m.group(2) or m.group(1)
        return _cones(lo, hi, v, band=lo != hi)
    if _WORD.match(v) or _FACE.match(v):
        return Value("word", v, words=(v,))
    if m := _WORDS.match(v):
        return Value("words", v, words=tuple(m.group(1).split(", ")))
    if m := _TEXT.match(v):
        return Value("text", v, words=(m.group(1),))
    band = _BAND.match(v)
    if band is not None:
        lo_text, hi_text, unit = band.group(1), band.group(2), band.group(3)
        if lo_text is None and hi_text is None:
            raise ValueError("a band gives its least, its most or both")
    else:
        point = _POINT.match(v)
        if point is None:
            raise ValueError("it isn't a value the ledgers' grammar reads")
        lo_text = hi_text = point.group(1)
        unit = point.group(2)
    is_band = band is not None
    if unit == "cone":
        return _cones(lo_text, hi_text, v, band=is_band)
    if unit in COUNTED:
        return _counted(lo_text, hi_text, unit, v)
    units = _unit(unit)
    least = None if lo_text is None else Q_(float(lo_text), units)
    most = None if hi_text is None else Q_(float(hi_text), units)
    if least is not None and most is not None and least.magnitude > most.magnitude:
        raise ValueError("the band's least is over its most")
    places = (_places(lo_text or ""), _places(hi_text or ""))
    return Value("quantity", v, least, most, band=is_band, places=places)


def _flags(cell: str) -> tuple[tuple[str, ...], str | None]:
    flags = tuple(f for f in _FLAG_SPLIT.split(cell.strip()) if f)
    bad = [f for f in flags if f not in FLAGS]
    if not bad:
        return flags, None
    return flags, f"its flag {', '.join(bad)} isn't one of {', '.join(sorted(FLAGS))}"


def parse_ledger(text: str, kiln: str, path: Path | None = None) -> Ledger:
    """A ledger from its text. A header that isn't a ledger's refuses the whole file
    (``LedgerError``); a row it can't read is reported in ``problems`` and kept with no value."""
    where = str(path) if path is not None else kiln
    reader = csv.reader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE)
    lines = [(i, r) for i, r in enumerate(reader, start=1) if any(c.strip() for c in r)]
    if not lines:
        raise LedgerError(f"{where} is empty: a ledger starts with its header")
    _, header = lines[0]
    columns = tuple(c.strip() for c in header)
    if columns != COLUMNS:
        raise LedgerError(
            f"{where}'s header is {' '.join(columns)!r}, not a ledger's ({' '.join(COLUMNS)})"
        )
    problems: list[str] = []
    rows: dict[int, Row] = {}
    twice: set[int] = set()
    for line, cells in lines[1:]:
        if len(cells) != len(columns):
            problems.append(
                f"line {line}: {len(cells)} cells, not the header's {len(columns)}: not read"
            )
            continue
        d = dict(zip(columns, cells, strict=True))
        number = d["n"].strip()
        if not re.fullmatch(r"[1-9][0-9]*", number):
            problems.append(f"line {line}: its number {number!r} isn't a row's number: not read")
            continue
        n = int(number)
        why: list[str] = []
        value: Value | None = None
        try:
            value = read_value(d["value"])
        except ValueError as e:
            why.append(f"its value {d['value'].strip()!r} can't be read: {e}")
        status = d["status"].strip()
        if status not in STATUSES:
            why.append(f"its status {status!r} isn't one the record knows")
        elif status == "not_given" and value is not None and value.kind != "not_given":
            why.append(f"its status is not_given, but its value {value.written!r}")
            value = None
        flags, bad_flag = _flags(d["flag"])
        if bad_flag is not None:
            problems.append(f"row {n}: {bad_flag}")
        if why:
            problems.append(f"row {n}: {'; '.join(why)}")
        if n in rows or n in twice:
            twice.add(n)
            continue
        rows[n] = Row(
            kiln=kiln,
            n=n,
            fact=d["fact"].strip(),
            written=d["value"].strip(),
            status=status,
            source=d["source"].strip(),
            field=d["field"].strip(),
            flags=flags,
            note=d["note"].strip(),
            value=value,
            unread="; ".join(why) or None,
        )
    for n in sorted(twice):
        rows.pop(n, None)
        problems.append(f"row {n}: its number is given twice, so neither row can be cited")
    return Ledger(kiln, path, columns, dict(sorted(rows.items())), tuple(problems))


def read_ledger(path: str | Path, kiln: str | None = None) -> Ledger:
    """A ledger from its file (``<kiln>.tsv``)."""
    p = Path(path)
    return parse_ledger(p.read_text(encoding="utf-8-sig"), kiln or p.stem, p)


def find_ledger(folder: str | Path, kiln: str) -> Path | None:
    """A kiln's ledger in the record's folder: ``ledgers/<group>/<kiln>.tsv`` (or
    ``<group>/<kiln>.tsv`` where the folder is the ledgers' own); None where there is none. A kiln
    with a ledger in two groups is refused: the reader can't tell which is its record."""
    root = Path(folder)
    base = root / "ledgers" if (root / "ledgers").is_dir() else root
    if not base.is_dir():
        return None
    found = sorted(g / f"{kiln}.tsv" for g in base.iterdir() if (g / f"{kiln}.tsv").is_file())
    if len(found) > 1:
        raise LedgerError(
            f"{kiln} has a ledger in {' and '.join(str(p.parent.name) for p in found)}: the "
            "record must hold one"
        )
    return found[0] if found else None


__all__ = [
    "COLUMNS",
    "COUNTED",
    "FLAGS",
    "NOT_FACTS",
    "STATUSES",
    "UNITS",
    "Ledger",
    "LedgerError",
    "Row",
    "Value",
    "find_ledger",
    "parse_ledger",
    "read_ledger",
    "read_value",
]
