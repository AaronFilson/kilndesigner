"""Auditing a reference design against the review's confirmed record (ADR 0018, Phase 4).

The record is a folder, given as an argument: the tracked one, ``docs/reviews/2026-11-18-designs``,
holds its files under ``record/`` (``decisions.yaml``, each finding's final state and fix;
``phase1-status.yaml``, each finding's book_supports and fix; ``conflicts.yaml``, the readings the
record keeps side by side) and the fact ledgers under ``ledgers/<group>/<kiln>.tsv``. A folder that
holds the files themselves reads too, with the round-2 adjudications
(``blind/adjudication-*.yaml``) where it has them. ``audit`` checks a design against it:

- every finding the design cites exists, and is this kiln's or names this kiln in its ``also``,
  or, cited by a question, is one a conflict filed on this kiln names, wherever it is filed
  (final-fixes item 13);
- a finding the record rejects is cited only by a reading that says so (flagged, or its reason
  naming the rejection), never as a value's support;
- a value citing an accepted-changed finding uses one of the numbers its fix gives (a check, not
  a proof: it flags what to read again);
- every finding the record accepts for this kiln, or leaves to the owner (state ``owner``), or
  files on another kiln with this one in its ``also``, is cited somewhere (or listed as not cited);
- every conflict of this kiln the record leaves open is entered as two or more readings, with a
  question citing its findings; one the record settles (``settled_by``) wants its settled value,
  never left open, the other readings beside it as notes (``conflict_problems``);
- every book name maps a side as its view says (from the front, a figure's left is the frame's
  left; from the back, the frame's right), and names a side or an axis the frame has;
- every page cited is a page of the book, and every figure one the kiln's record names;
- against the kiln's fact ledger (A11, ``ledger_problems``): every row is cited, by a value, a
  not_given or a not_modelled entry; a citing value equals its row's value; their statuses agree.

It reads the record as data and the design as data: nothing of the engine.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from types import UnionType
from typing import TYPE_CHECKING, Any, Literal, Union, get_args, get_origin

import pint
import yaml
from pydantic import BaseModel

from kilndesigner.design2.bands import add
from kilndesigner.design2.derive import Resolver, axis_of, working
from kilndesigner.design2.design import Follows, Missing, NotModelled, Question, effective
from kilndesigner.design2.frame import Datum
from kilndesigner.design2.ledger import Ledger, LedgerError, Row, Value, find_ledger, read_ledger
from kilndesigner.design2.parts import PartBase
from kilndesigner.design2.reference import copies_of
from kilndesigner.design2.sources import LEDGER_REF
from kilndesigner.design2.values import (
    Constant,
    FieldSourced,
    NotGiven,
    NotGivenError,
    Offset,
    Range,
    Reading,
    Rule,
    RuleEntry,
    Source,
    Sourced,
    Takes,
    Valued,
    cone_order,
    dimension_of,
    field_type,
    fits_kind,
    is_angle,
    is_cone,
    kind_of,
    named,
    settled,
    takes_of,
)
from kilndesigner.design2.walk import Node, nodes
from kilndesigner.units import Q_, Length, ureg

if TYPE_CHECKING:
    from kilndesigner.design2.bands import Q
    from kilndesigner.design2.design import Design

BOOK_PAGES = 320
"""The Kiln Book, 4th ed.: its last page, so a page past it is a slip."""

ACCEPTED = ("accept", "accept-changed", "confirmed", "accept-change", "accepted")
REJECTED = ("reject", "rejected", "refuted", "refute")

SIDES = {"left", "right", "front", "back"}
VIEWS: dict[str, dict[str, str]] = {
    "from-front": {"left": "left", "right": "right"},
    "from-back": {"left": "right", "right": "left"},
    "from-left": {"left": "back", "right": "front"},
    "from-right": {"left": "front", "right": "back"},
}
"""A figure's own left and right in the frame, by where it is seen from."""

NUMBER = re.compile(r"(\d+(?:\.\d+)?)(?:\s*(?:½|¼|¾))?")


@dataclass
class Record:
    decisions: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    phase1: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    adjudications: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    conflicts: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    folder: Path | None = None
    """The record's folder, where each kiln's fact ledger is found (``ledgers/<group>/<kiln>.tsv``);
    None for a record built in memory."""
    ledgers: dict[str, Ledger] = field(default_factory=dict[str, Ledger])
    """The fact ledgers by kiln: given, or read from the folder when first asked for."""

    def ledger(self, kiln: str) -> Ledger | None:
        """A kiln's fact ledger, or None where the record holds none. A kiln with a ledger in two
        of the folder's groups is refused (``LedgerError``): the record must hold one."""
        if kiln not in self.ledgers and self.folder is not None:
            path = find_ledger(self.folder, kiln)
            if path is not None:
                self.ledgers[kiln] = read_ledger(path, kiln)
        return self.ledgers.get(kiln)

    def entry(self, fid: str) -> dict[str, Any] | None:
        return self.decisions.get(fid) or self.adjudications.get(fid) or self.phase1.get(fid)

    def state(self, fid: str) -> str:
        d = self.decisions.get(fid)
        if d is not None:
            return str(d.get("state", ""))
        a = self.adjudications.get(fid) or self.phase1.get(fid) or {}
        return str(a.get("verdict", ""))

    def text(self, kiln: str) -> str:
        """All the record says of a kiln, to look figures up in."""
        parts: list[str] = []
        for table in (self.decisions, self.phase1, self.adjudications):
            for e in table.values():
                if e.get("kiln") == kiln or kiln in str(e.get("also", "")):
                    parts.append(" ".join(str(v) for v in e.values()))
        return " ".join(parts)


def load_record(base: str | Path) -> Record:
    """The record from its folder: the tracked one (``docs/reviews/2026-11-18-designs``, its files
    under ``record/``, its ledgers under ``ledgers/``), or a folder holding the files themselves."""
    root = Path(base)
    files = root / "record" if (root / "record").is_dir() else root

    def read(path: Path) -> Any:
        return yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None

    rec = Record(folder=root)
    for d in (read(files / "decisions.yaml") or {}).get("decisions", []):
        rec.decisions[str(d["id"])] = d
    for f in (read(files / "phase1-status.yaml") or {}).get("findings", []):
        rec.phase1[str(f["id"])] = f
    for path in sorted((files / "blind").glob("adjudication-*.yaml")):
        for a in (read(path) or {}).get("adjudications", []):
            rec.adjudications[str(a["id"])] = a
    rec.conflicts = list((read(files / "conflicts.yaml") or {}).get("conflicts", []))
    return rec


def also(entry: dict[str, Any]) -> set[str]:
    """The other kilns a finding is filed on too (its ``also``): the items that name a kiln. An
    item that is a mapping names a file where the same fix applies (the dataset, a kiln's doc),
    not a kiln."""
    items: Any = entry.get("also")
    if not isinstance(items, list):
        items = [items] if isinstance(items, str) else []
    return {x for x in items if isinstance(x, str)}  # pyright: ignore[reportUnknownVariableType]


@dataclass(frozen=True)
class Problem:
    level: str
    """'error' (the record says otherwise) or 'check' (read it again)."""
    path: str
    says: str


def _numbers(text: str) -> set[float]:
    """The numbers a text prints, as printed (fractions ½, ¼, ¾ and 1/2 forms added in)."""
    out: set[float] = set()
    text = re.sub(
        r"(\d+)\s+(\d)/(\d)",
        lambda m: str(int(m.group(1)) + int(m.group(2)) / int(m.group(3))),
        text,
    )
    for m in NUMBER.finditer(text):
        n = float(m.group(1))
        tail = text[m.end(1) : m.end(1) + 1]
        n += {"½": 0.5, "¼": 0.25, "¾": 0.75}.get(tail, 0.0)
        out.add(n)
    return out


def _value_numbers(v: Valued[Any]) -> set[float]:
    """A value's numbers in each unit a fix may print them in (a length in inches, feet,
    metres, centimetres and millimetres), unsigned."""
    out: set[float] = set()
    for key in ("value", "least", "most", "nominal"):
        x = getattr(v, key)
        if x is None or not hasattr(x, "magnitude"):
            continue
        if x.check("[length]"):
            out |= {abs(float(x.to(u).magnitude)) for u in ("inch", "foot", "m", "cm", "mm")}
        else:
            out.add(abs(float(x.magnitude)))
    return out


def _matches(mine: set[float], printed: set[float]) -> bool:
    return any(abs(a - b) <= 0.015 * max(1.0, abs(b)) for a in mine for b in printed)


def _cited(design: Design) -> list[tuple[str, str, BaseModelLike, bool]]:
    """Every finding a design cites, in it and in each of its variants (each worked out as a
    design, R5-9): its path, the finding, the record citing it, and whether that record is taken
    from the design this one follows (its finding is that design's)."""
    out: list[tuple[str, str, BaseModelLike, bool]] = []
    seen: set[tuple[str, str]] = set()
    for name, d in [("", design), *((n, design.with_variant(n)) for n in design.variants)]:
        for node in nodes(d):
            v = node.value
            if isinstance(v, Source | Question):
                for fid in v.findings or []:
                    if (node.path, fid) in seen:
                        continue
                    seen.add((node.path, fid))
                    where = f"variant {name}: {node.path}" if name else node.path
                    out.append((where, fid, v, d.inherited(node.path)))
    return out


BaseModelLike = Any

OTHER_DOCUMENT = re.compile(r"\b[\w-]+\.md\b")
"""A page that names a document of its own by its file (a research note: 'kiln-fuels.md §5',
'curved-kilns.md, Part B, ... p.3, citing TMS 402'): its numbers aren't the book's, so the book's
page count doesn't bound them (r5a-1). Only the explicit form counts: a word beside a book page
('p.941 top') names no document."""

_PAGE_ITEM = (
    r"(?:captions?\s+)?(?:pp?\.\s?\d+(?:\s?[-–]\s?\d+)?|\d+(?:\s?[-–]\s?\d+)?"
    r"|Figs?\.?\s\d+-\d+[a-z]?|Tables?\s\d+-\d+)"
)
BOOK_PAGE = re.compile(rf"^{_PAGE_ITEM}(?:\s*(?:[;,]|\band\b)?\s*{_PAGE_ITEM})*$")
"""A page of the book, well formed (r5a-1): its pages ('p.161', 'pp.160–161', 'pp.94, 201'), a
caption's ('p.202; caption p.203'), and figures or tables beside them ('p.296 Fig 5-12'), joined
by ';', ',' or 'and'; nothing else."""

_FIGURE = re.compile(r"(?:Figs?\.?|Tables?)\s\d+-\d+[a-z]?")


def page_problems(page: str) -> list[str]:
    """What is wrong with a cited page (r5a-1): a page of the book is well formed (``BOOK_PAGE``),
    names a page (p. or pp.), and each of its pages is one of the book's, a range running forward;
    another document is named by its file (``OTHER_DOCUMENT``). A page string that is neither
    names no page."""
    if OTHER_DOCUMENT.search(page):
        return []
    if not BOOK_PAGE.match(page.strip()) or not re.search(r"\bpp?\.", page):
        return [
            f"page {page!r} names no page of the book ('p.N', 'pp.N–M', a figure beside it) and "
            "no other document ('<file>.md ...')"
        ]
    out: list[str] = []
    bare = _FIGURE.sub(" ", page)
    for n in re.findall(r"\d+", bare):
        if not 1 <= int(n) <= BOOK_PAGES:
            out.append(f"page {n} isn't a page of the book")
    for a, b in re.findall(r"(\d+)\s?[-–]\s?(\d+)", bare):
        if int(a) > int(b):
            out.append(f"pages {a}–{b} run backward")
    return out


def audit(design: Design, record: Record, kiln: str | None = None) -> list[Problem]:
    """The design against the record (the module's docstring). ``kiln``: the record's name for the
    kiln, where the design doesn't give it (a user's design has no reference: the PNW kiln's record
    is ``example-pnw-hybrid-crossdraft``)."""
    if kiln is None:
        kiln = design.reference.kiln if design.reference is not None else design.name
    out: list[Problem] = []
    cited = _cited(design)
    seen: set[str] = set()
    named = {f for c in record.conflicts if c.get("kiln") == kiln for f in conflict_ids(c)}
    for path, fid, v, taken in cited:
        seen.add(fid)
        if taken:
            continue  # taken through follows: the finding is the design it follows' (R5-9)
        entry = record.entry(fid)
        if entry is None:
            out.append(Problem("error", path, f"cites {fid}, which the record doesn't have"))
            continue
        asks = isinstance(v, Question) and fid in named  # the conflict's own (final-fixes 13)
        if entry.get("kiln") not in (None, kiln) and kiln not in also(entry) and not asks:
            out.append(Problem("error", path, f"cites {fid}, a finding on {entry.get('kiln')}"))
        state = record.state(fid)
        if state in REJECTED:
            reason = str(getattr(v, "reason", "") or "")
            flagged = (
                getattr(v, "reading", None) == "flagged" or "reject" in reason or "refut" in reason
            )
            if not flagged:
                out.append(
                    Problem(
                        "error", path, f"cites {fid}, which the record {state}s: flag it, or say so"
                    )
                )
        if state == "accept-changed" and isinstance(v, Valued):
            fix = str(record.decisions.get(fid, {}).get("fix", ""))
            mine = _value_numbers(v)
            if mine and fix and not _matches(mine, _numbers(fix)):
                out.append(
                    Problem(
                        "check", path, f"cites {fid} (accept-changed); its fix gives {fix[:140]!r}"
                    )
                )
    for fid, d in record.decisions.items():
        state = str(d.get("state", ""))
        if fid in seen or state not in (*ACCEPTED, "owner"):
            continue
        if d.get("kiln") == kiln:
            filed = ""
        elif kiln in also(d):
            filed = f", filed on {d.get('kiln')} with this kiln in its also"
        else:
            continue
        fix = str(d.get("fix", ""))[:140]
        out.append(Problem("check", "(not cited)", f"{fid} ({state}{filed}): {fix}"))
    out += conflict_problems(design, record, kiln)
    for i, bn in enumerate(design.frame.book_names):
        where = f"frame.book_names[{i}]"
        word = bn.frame.split()[0].strip(",;:").lower() if bn.frame.split() else ""
        if word not in SIDES | {"x", "y", "z", "+x", "-x", "+y", "-y", "along", "across", "up"}:
            out.append(
                Problem(
                    "check",
                    where,
                    f"{bn.frame!r} doesn't start with a side or an axis of the frame",
                )
            )
        book = bn.book.lower()
        if bn.view in VIEWS:
            for side, frame_side in VIEWS[bn.view].items():
                if re.search(rf"\b{side}\b", book) and frame_side not in bn.frame.lower():
                    out.append(
                        Problem(
                            "error",
                            where,
                            f"seen {bn.view}, the figure's {side} is the frame's {frame_side}, "
                            f"not {bn.frame!r}",
                        )
                    )
    text = record.text(kiln) + " " + " ".join(design.reference.figures if design.reference else [])
    own = _ledger_of(record, kiln)
    if not isinstance(own, str):  # the figures the kiln's ledger names too (R5-9)
        text += " " + " ".join(f"{r.fact} {r.source} {r.field} {r.note}" for r in own.rows.values())
    walked: set[tuple[str, str]] = set()
    for name, d in [("", design), *((n, design.with_variant(n)) for n in design.variants)]:
        for node in nodes(d):  # a variant's parts and values too, its added parts among them
            s = node.value
            rule = isinstance(s, Rule | RuleEntry)  # a rule's page is a source's (R5-7, r4-14)
            if not (isinstance(s, Source) or rule) or (node.path, repr(s)) in walked:
                continue
            walked.add((node.path, repr(s)))
            where = f"variant {name}: {node.path}" if name else node.path
            page_of = getattr(s, "page", None)
            if page_of:
                out += [Problem("error", where, p) for p in page_problems(page_of)]
            if not isinstance(s, Source):
                continue
            if s.confirm is not None:
                out.append(Problem("check", where, f"pending: {s.confirm.check}"))
            if s.figure:
                for fig in re.findall(r"\d+-\d+", s.figure):
                    if fig not in text:
                        said = f"Fig {fig} isn't named in the kiln's record"
                        out.append(Problem("check", where, said))
    return out + ledger_problems(design, record, kiln)


def conflict_ids(c: dict[str, Any]) -> set[str]:
    """The findings a conflict of the record names."""
    return set(re.findall(r"g\d+-(?:adv-)?\d+", str(c.get("findings", ""))))


def conflict_problems(design: Design, record: Record, kiln: str) -> list[Problem]:
    """Each conflict the record files on this kiln, as the record leaves it:

    - an open one (no ``settled_by``) is entered as two or more readings citing its findings, with
      a question citing them all, for the owner's copy;
    - a settled one (``settled_by``: a further reading or the owner's recorded words settle it)
      wants its settled value, citing its findings: no question is asked, and the other readings
      may stay beside it as notes, untaken; a value citing its findings that leaves its readings
      open, none taken, is an error, the record having settled it (final-fixes item 2)."""
    out: list[Problem] = []
    mine = [c for c in record.conflicts if c.get("kiln") == kiln]
    still = {f for c in mine if not c.get("settled_by") for f in conflict_ids(c)}
    for c in mine:
        ids = conflict_ids(c)
        said = f"the conflict {sorted(ids)} ({str(c.get('value', ''))[:80]})"
        if c.get("settled_by"):
            out += _settled_problems(design, ids, still, said)
            continue
        asked = any(set(q.findings or []) >= ids for q in design.questions.values())
        read = any(
            isinstance(n.value, Sourced)
            and n.value.readings is not None
            and ids & {f for r in n.value.readings for f in (r.findings or [])}
            for n in nodes(design)
        )
        if not (asked and read):
            said += " isn't entered as readings with its question"
            out.append(Problem("error", "(conflicts)", said))
    return out


def _settled_problems(design: Design, ids: set[str], still: set[str], said: str) -> list[Problem]:
    """A settled conflict's: its value entered, citing its findings, and never left open. A value
    left open whose readings cite a finding an open conflict of the kiln names too (``still``) is
    that conflict's, never this one's: one finding may stand in both (Kähler's g6-20)."""
    citing = [
        n
        for n in nodes(design)
        if isinstance(n.value, Source) and ids & set(n.value.findings or [])
    ]
    if not citing:
        said += " is settled (settled_by): enter its settled value, citing its findings"
        return [Problem("error", "(conflicts)", said)]
    out: list[Problem] = []
    for n in nodes(design):
        v = n.value
        if not (isinstance(v, Sourced) and v.open):
            continue
        cited = {f for r in v.readings or [] for f in (r.findings or [])}
        if ids & cited and not still & cited:
            out.append(
                Problem(
                    "error",
                    n.path,
                    f"{said} is settled (settled_by), but its readings are left open: take the "
                    "settled reading, the others kept beside it as notes",
                )
            )
    return out


# ---- the fact ledgers (A11) ---------------------------------------------------------------------

ROUNDING = 0.005
"""How near a citing value must be to its row's number to equal it (A11): within half a unit of
the row's last printed decimal (13.3 in holds 13.25 to 13.35 in) or within 0.5 % of it, whichever
is more, so a unit converted and rounded agrees (177.17 in is the printed 4.5 m); a whole number
is read as printed, to the 0.5 %."""

NOT_GIVEN_ROWS = frozenset({"not_given", "assumed-no-basis", "v1-only"})
"""The rows a value not given agrees with: the book doesn't give it; the record's value has no
basis (A1: with none, the value is not_given); or it is the v1 design's alone."""

type Verdict = Literal["same", "near", "apart"]
"""A citing value against its row: the same; overlapping it, but not the same (a check); or
apart from it (an error)."""


def tolerance(number: float, places: int) -> float:
    """How far a value may lie from a row's number and equal it (``ROUNDING``)."""
    half = 0.5 * 10.0**-places if places > 0 else 0.0
    return max(half, ROUNDING * abs(number), 1e-9 * max(1.0, abs(number)))


class _Apart(Exception):  # noqa: N818 - a verdict, not an error
    """A row's value and a citing value that aren't of one kind, saying why."""


@dataclass(frozen=True)
class _Got:
    """What a citing record gives, to compare with its row: a band (an end None where it is left
    out, or open), a word or words (with the printed words a text may be), not given, or solved."""

    shape: Literal["band", "word", "not_given", "solved"]
    said: str
    lo: object = None
    hi: object = None
    words: frozenset[str] = frozenset()
    texts: tuple[str, ...] = ()
    distance: bool = False
    """A length whose sign is its direction (a position's distance, a pattern's pitch): a row
    giving its size agrees in either sign."""
    nominal: object = None
    """A band's nominal: the point the design writes, or a worked band's point (its inputs'
    points worked through), None where it has none (R5-4)."""
    claims: bool = False
    """Whether the design writes that nominal on the value itself, resting on the band's row: a
    row that gives no nominal then disagrees (a worked point, or a nominal citing its own row
    through its own source, claims nothing of the band's row)."""


@dataclass(frozen=True)
class _Ends:
    """A row's number or band as the range each end holds (its rounding), in one unit (None for a
    count's plain numbers); an end None is left out."""

    unit: Any
    least: tuple[float, float] | None
    most: tuple[float, float] | None
    size: bool
    """Whether the row lies at or above zero: a size, which a distance may give in either sign."""
    nominal: tuple[float, float] | None = None
    """The range the row's nominal holds, where it gives one (R5-4)."""


@dataclass
class _Context:
    """A design worked out for the citations in it: its resolver, its nodes by model."""

    design: Design
    resolver: Resolver
    index: dict[int, Node]

    @classmethod
    def of(cls, d: Design) -> _Context:
        return cls(d, Resolver(d), {id(n.value): n for n in nodes(d)})


@dataclass(frozen=True)
class _Cite:
    ref: str
    where: str
    node: Node
    ctx: _Context


def _shown(node: Node) -> str:
    """A node's path as a design names it: a reading as '<value>#<id>'."""
    path = node.path or "(the design)"
    if isinstance(node.value, Reading):
        return re.sub(r"\.readings\[\d+\]$", f"#{node.value.id}", path)
    return path


def _cites(ctx: _Context, prefix: str = "") -> list[_Cite]:
    """Every citation of a ledger row in a design, on a source, on a not-given form (a face, a
    relation or a lining not given, final-fixes item 15) or on a question (the owner's question a
    row records), but a copy's inherited ones (its base's, A4)."""
    out: list[_Cite] = []
    for node in nodes(ctx.design):
        s = node.value
        rows = s.ledger if isinstance(s, Source | NotGiven | Question) else None
        if (
            ctx.design.mode == "user"
            and ctx.design.follows is not None
            and ctx.design.inherited(node.path)
        ):
            continue  # a user's follower starts from its base's values: its rows are the base's
        if rows and not copies_of(ctx.design, node.path):
            out += [_Cite(ref, prefix + _shown(node), node, ctx) for ref in rows]
    return out


def _all_cites(design: Design) -> list[_Cite]:
    """The design's citations, and each variant's own (a value it sets, a part it adds), each
    checked in the variant worked out as a design: a citation is the variant's own where its
    path, its row or its record differ from the design's, so a variant's value at a path the
    design also holds, citing the same row, is compared like any other (R5-4)."""

    def key(c: _Cite) -> tuple[str, str, str]:
        return c.node.path, c.ref, repr(c.node.value)

    out = _cites(_Context.of(design))
    seen = {key(c) for c in out}
    for name in design.variants:
        ctx = _Context.of(design.with_variant(name))
        out += [c for c in _cites(ctx, f"variant {name}: ") if key(c) not in seen]
    return out


def _ledger_of(record: Record, kiln: str) -> Ledger | str:
    """A kiln's ledger, or why the record gives none."""
    try:
        found = record.ledger(kiln)
    except LedgerError as e:
        return str(e)
    return found if found is not None else f"the record holds no ledger for {kiln}"


def ledger_problems(design: Design, record: Record, kiln: str | None = None) -> list[Problem]:
    """The design against its kiln's fact ledger (A11), and each row it cites against the row:

    - every row that is a fact (all but the v1 design's values and the extras, the prototype
      values no row supports) is cited, by a value, a not_given, a gap or a not_modelled entry, in
      the design or in one of its variants (each worked out as a design); a copy's (``like``)
      inherited citations are its base's;
    - each citation resolves: its kiln's ledger is in the record, its row is there and read, and
      isn't an extra (a block of the sources table, which values share, cites none: that is
      refused when the design is read);
    - a citing value equals its row's value: the row's number converted to the value's field (an
      angle on a ratio's field by its tangent), the value as written, worked out where it is derived
      or the same as another, each end within the row's rounding (``ROUNDING``); bands compared as
      intervals, an end left out only against an end left out, and a band's nominal against the
      row's (a nominal the design writes where the row gives none disagrees, R5-4). One that only
      overlaps its row is an error, as one apart from it is (R5-4); a count is exact. A length
      whose sign is its direction (its field takes a distance or a pitch, A2) agrees in either
      sign with a row giving its size; a position agrees by its distance from its datum or from
      any datum that datum rests on, or by its place in the frame, and a position's or a datum's
      own source is compared so. A word, a cone and words (as a set) are the row's; a text is the
      value's words or its printed words (a check where neither is, words for people read again);
    - a value not given agrees with a row not given, assumed with no basis (A1) or the v1
      design's alone; a value the tool solves, with a row not given (a check against a number);
    - the statuses agree: the citing source's, through its sources block, is the row's; a value
      not given, a row not given, assumed with no basis or v1-only;
    - a not_modelled entry is the fact left out, so nothing else is compared; a gap is a part not
      given, so its row is too (else a check); a not-given form citing its row (a face, a relation
      or a lining not given) agrees as a value not given does, and so does a question citing the
      row of the owner's question it asks (its answer not given);
    - a relation's, a list's or a word's own source (``field_sources``) and a qualifier's
      (``faces_source``, ``ends_source``) are compared by the field's words, and by their status.

    In user mode (final-fixes item 7) a row is cited only by a value that claims it: each citing
    value is compared with its row, and a row no value cites is no problem, nor a kiln with no
    ledger in the record."""
    kiln = kiln or (design.reference.kiln if design.reference is not None else design.name)
    user = design.mode == "user"
    out: list[Problem] = []
    own = _ledger_of(record, kiln)
    if isinstance(own, str):
        if not user:
            out.append(Problem("error", "(ledger)", own))
    else:
        out += [Problem("check", f"(ledger {kiln})", p) for p in own.problems]
    cited: set[str] = set()
    cites = _all_cites(design)
    for c in cites:
        cited.add(c.ref)
        out += _check(c, record)
        out += _page_row(c, record)
    out += _evidence_rows(design, record)
    if not isinstance(own, str) and not user:
        for row in own.rows.values():
            if row.is_fact and row.ref not in cited:
                said = f"not cited: {row.fact} ({row.written}, {row.status})"
                out.append(Problem("error", row.ref, said))
        out += by_path(design, own, cites)
        out += uncited(design)
        out += relation_problems_(design)
        out += part_rows(design, own)
        out += taken_problems(design, kiln)
    return out


def taken_problems(design: Design, kiln: str) -> list[Problem]:
    """In reference mode, every record a design takes through follows cites a row of its own
    ledger (R5-11), so a fact printed for the base alone (kit 24's bottom burners, its setter gap)
    never passes to the follower unseen: the follower cites the row that states it here,
    overrides it, or drops it. A user's design takes its base's values as its starting point."""
    if design.mode != "reference" or design.follows is None:
        return []
    base = design.follows.design
    out: list[Problem] = []
    for node in nodes(design):
        v = node.value
        if not isinstance(v, Source) or not design.inherited(node.path):
            continue
        if node.path.startswith(("sources.", "constants.")):
            continue  # a shared block: the records citing it cite their rows
        if isinstance(v, Sourced) and v.readings is not None:
            continue  # each reading cites its own
        unsaid = isinstance(v, Valued) and v.not_given is not None
        worked = isinstance(v, Valued) and (v.derive is not None or v.same_as is not None)
        status = effective(design, v).get("status")
        if not unsaid and (worked or status in (None, "user", "derived")):
            continue  # it claims nothing of its own
        if any(r.partition("#")[0] == kiln for r in v.ledger or []):
            continue
        said = (
            f"is taken through follows from {base}, and cites no row of {kiln}'s ledger: cite "
            "the row that states it here, override it, or drop it (R5-11)"
        )
        out.append(Problem("error", _shown(node), said))
    return out


# ---- every row by its path, and every claim cited (R4-3) ---------------------------------------

ROW_PATH = re.compile(
    r"^(?:parts\.|datums\.)?([a-z][a-z0-9-]*(?:\.[a-z_][a-z0-9_-]*|\[\d+\]|#[a-z0-9-]+)*)$"
)
"""A path as a ledger row's field names it (R4-3): the design's path, 'parts.' or 'datums.'
before it allowed; a reading by '#<id>', a band's end by '.least', '.most' or '.nominal', a plain
field of a model by its name."""

COUNT_PATH = re.compile(r"^count:([a-z-]+)(?::([a-z-]+))?$")
"""A count row's path (R4-3, r3-3; R5-3): 'count:<kind>' or 'count:<kind>:<role>', the number of
the design's parts of a kind (of that role), each counted by its own count where it has one, so a
part added with no row of its own (a third chamber, a fourth door) disagrees with the row."""


def _counted(d: Design, kind: str, role: str | None) -> _Got:
    """The design's count of a kind of part (of a role), each part by its own count where it has
    one (an opening's, a flue's), as a band; not given where one isn't (R5-3)."""
    lo = hi = 0
    for p in d.parts.values():
        if getattr(p, "kind", None) != kind:
            continue
        if role is not None and settled(getattr(p, "role", None)) != role:
            continue
        count = getattr(p, "count", None)
        if count is None:
            lo, hi = lo + 1, hi + 1
            continue
        ways = count.every() if isinstance(count, Sourced) else [count]
        ends = [(w.value, w.value) if w.value is not None else (w.least, w.most) for w in ways]
        if any(a is None or b is None for a, b in ends):
            return _Got("not_given", f"a {kind}'s count isn't given")
        lo += min(int(a) for a, _ in ends)  # pyright: ignore[reportArgumentType]
        hi += max(int(b) for _, b in ends)  # pyright: ignore[reportArgumentType]
    said = f"the design has {lo}" if lo == hi else f"the design has {lo} to {hi}"
    return _Got("band", said, lo, hi)


BAND_ENDS = ("least", "most", "nominal")


def row_paths(row: Row) -> list[str] | None:
    """The design paths a row's field names (R4-3), or None where it names none. A field is its
    paths, ' ; ' between them, then ' — ' and words for people; one starting 'none' names no value
    (a fact compared through its citation alone: a part's, a gap's, a not_modelled entry's)."""
    head = row.field.split(" — ", 1)[0].strip()
    if not head or head.startswith("none"):
        return None
    out: list[str] = []
    for entry in head.split(" ; "):
        token = entry.strip()
        m = ROW_PATH.match(token)
        out.append(token if COUNT_PATH.match(token) or m is None else m.group(1))
    return out


def by_path(design: Design, ledger: Ledger, cites: list[_Cite]) -> list[Problem]:
    """Every row with a value and a path, compared with the design's value at that path, whether
    or not that value cites it (R4-3): the design's own, or a variant's where the path is the
    variant's alone; a band's end, a count of parts or a plain field as the path says. A path that
    names nothing is reported, to be fixed in the ledger; a row compared through the citation of
    the value at its path isn't compared twice."""
    designs = [design, *(design.with_variant(v) for v in design.variants)]
    places = [(_Context.of(x), {_shown(n): n for n in nodes(x)}) for x in designs]
    seen = {(c.ref, _shown(c.node)) for c in cites}
    out: list[Problem] = []
    for row in ledger.rows.values():
        if not row.is_fact or row.value is None or row.known_status is None:
            continue
        for path in row_paths(row) or []:
            out += _row_at(row, path, places, seen)
    return out


def _row_at(
    row: Row, path: str, places: list[tuple[_Context, dict[str, Node]]], seen: set[tuple[str, str]]
) -> list[Problem]:
    head = f"by its path {path}: {row.fact}"
    count = COUNT_PATH.match(path)
    if count is not None:
        d = places[0][0].design
        return _judge(row, [_counted(d, count.group(1), count.group(2))], int, head)
    base, _, end = path.rpartition(".")
    if end not in BAND_ENDS:
        base, end = path, ""
    for ctx, index in places:
        node = index.get(base)
        if node is not None and end and isinstance(node.value, Valued):
            return _end_judge(row, node.value, end, head)
        if node is not None:
            if not end and (row.ref, base) in seen:
                return []  # compared through its citation
            return _judge(row, *_at(ctx, node, end), head)
        owner, _, written = base.rpartition(".")
        model = index.get(owner or "(the design)")  # a root field: the design's own (R5-9)
        fields = type(model.value).model_fields if model is not None else {}
        field = next((n for n, f in fields.items() if (f.alias or n) == written), written)
        if not end and model is not None and field in fields:  # by the name the YAML writes
            x = getattr(model.value, field)
            info = fields[field]
            kind = _given_kind(field_type(info))
            if not isinstance(x, BaseModel | type(None)):
                return _judge(row, [_point(x, kind, (), f"its {written} is")], kind, head)
    said = f"{head}: the path names nothing of the design or its variants; fix the row's path"
    return [Problem("error", row.ref, said)]


def _at(ctx: _Context, node: Node, end: str) -> tuple[list[_Got], Any]:
    """What a path's node gives: a band's end, a value, a position or a datum's place."""
    v = node.value
    if end and isinstance(v, Valued):
        x = getattr(v, end)
        if v.not_given is not None or x is None:
            return [_Got("not_given", f"its {end} is not given")], kind_of(v)
        return [_Got("band", f"its {end} is", x, x)], kind_of(v)
    if isinstance(v, Sourced) and v.readings is not None:
        found: list[_Got] = []
        for i, r in enumerate(v.readings):
            sub = Node(f"{node.path}.readings[{i}]", node.field, r, node.parent)
            found += _gots(_Cite("", node.path, sub, ctx))[0]
        return found, kind_of(v)
    if isinstance(v, Offset):
        return _position(ctx, v, None), Length
    if isinstance(v, Datum):
        name = node.path.split(".", 1)[0]
        worked = ctx.resolver.each(lambda r: r.datum(name))
        return [_band(q, f"its place in the frame is{_on(on)}") for on, q in worked.items()], Length
    return _gots(_Cite("", node.path, node, ctx))


def _end_judge(row: Row, v: Valued[Any], end: str, head: str) -> list[Problem]:
    """A band's end against its row (R4-3): the row's number, or the row's band's end of the same
    name, holds the design's end; a row not given or with no basis wants no end at all."""
    x = getattr(v, end) if v.not_given is None else None
    assert row.value is not None
    if row.status in NOT_GIVEN_ROWS or row.value.kind == "not_given":
        if x is None:
            return []
        said = f"{head}: the row is {row.status}, but the design gives its {end}, {_shown_end(x)}"
        return [Problem("error", row.ref, said)]
    if x is None:
        return [
            Problem("error", row.ref, f"{head}: the row gives {row.written}; its {end} isn't given")
        ]
    rv = row.value
    want = rv.most if end == "most" and rv.most is not None else rv.least
    if want is None:
        want = rv.most
    if end == "nominal" and rv.nominal is not None:  # the row's band's own nominal (R5-4)
        want = rv.nominal
    if rv.kind == "cone":
        same = isinstance(x, str) and x == want
    else:
        try:
            ends = _ends(rv, kind_of(v))
            held = ends.most if end == "most" and ends.most is not None else ends.least or ends.most
            if end == "nominal" and ends.nominal is not None:
                held = ends.nominal
            m = _magnitude(x, ends.unit)
            same = held is not None and m is not None and held[0] <= m <= held[1]
        except _Apart:
            same = False
    if same:
        return []
    said = f"{head}: the row gives {row.written}; its {end} is {_shown_end(x)}"
    return [Problem("error", row.ref, said)]


def _judge(row: Row, gots: list[_Got], kind: Any, head: str) -> list[Problem]:
    if not gots:
        return []
    if row.status in NOT_GIVEN_ROWS and not all(g.shape in ("not_given", "solved") for g in gots):
        said = f"{head}: the row is {row.status}, but the design gives a value there"
        return [Problem("error", row.ref, said)]
    verdicts = [_verdict(row, g, kind)[0] for g in gots]
    if "same" in verdicts:
        return []
    level = "check" if "near" in verdicts else "error"
    assert row.value is not None
    end = row.value.least if row.value.least is not None else row.value.most
    unit = end.units if isinstance(end, pint.Quantity) else None
    said = "; ".join(_described(g, unit) for g in gots)
    return [Problem(level, row.ref, f"{head}: the row gives {row.written}; {said}")]


def uncited(design: Design) -> list[Problem]:
    """Every value of a reference design that claims a status cites a ledger row, or is worked
    from values that do (a derivation, a value taken as another, R4-3): one that cites none is an
    error. A value with readings cites on each reading, and a band may cite through its ends' own
    sources (each end given citing its row); a value not given or solved, and the user's own,
    claim nothing; a copy's inherited value is its base's. The prototypes' 412 such values were
    each cited to its row, a row added where the record had none (2026-11-24). Asked in reference
    mode only: a user's design cites a row only where it claims one.

    So does every source that says why a thing is in the design or where it is (r4-3): a part's
    own source, the row that the part is in the kiln (a copy's too, why it is taken as its base);
    a position's, where its place is given; and a field's own (``field_sources``: a relation the
    record states, fires, joins, within). So a part added, a copy made or a relation changed with
    no row of its own is an error, as a value is."""
    out: list[Problem] = []
    for node in nodes(design):
        v = node.value
        if node.path.startswith(("sources.", "constants.")):
            continue
        if isinstance(v, Source) and not isinstance(v, Valued):
            out += _uncited_source(design, node, v)
            continue
        if not isinstance(v, Valued):
            continue
        if isinstance(v, Sourced) and v.readings is not None:
            continue
        if v.not_given is not None or v.solve is not None or v.ledger or _cited_by_ends(v):
            continue
        s = effective(design, v)
        if s.get("status") in (None, "user", "derived") or v.derive or v.same_as:
            continue
        if copies_of(design, node.path):
            continue  # a copy's inherited value: its base's citation
        said = f"claims a status ({s.get('status')}) and cites no ledger row (R4-3)"
        out.append(Problem("error", _shown(node), said))
    return out


def _cited_by_ends(v: Valued[Any]) -> bool:
    """A band cited through its ends' own sources: each end it gives cites its row."""
    given = [s for x, s in ((v.least, v.least_source), (v.most, v.most_source)) if x is not None]
    return bool(given) and all(s is not None and bool(s.ledger) for s in given)


def _uncited_source(design: Design, node: Node, s: Source) -> list[Problem]:
    """Every source that claims a status cites its rows (R4-3, r4-3; R5-3, no exemptions): a
    part's, a copy's, a position's and a field's own, and a datum's, a springing's, a surface's, a
    floor stretch's, a stage's, an event's, a constant's, a nominal's and every other; a place not
    given claims nothing, and a copy's inherited source is its base's."""
    parent = node.parent
    if isinstance(parent, Offset) and node.field == "source" and parent.not_given is not None:
        return []
    if s.ledger or copies_of(design, node.path):
        return []
    status = effective(design, s).get("status")
    if status in (None, "user", "derived"):
        return []
    if isinstance(parent, PartBase) and node.field == "source":
        what = "a copy's own source" if parent.like is not None else "a part's own source"
    elif isinstance(parent, Offset) and node.field == "source":
        what = "a position's source"
    elif isinstance(parent, FieldSourced) and node.field == "field_sources":
        what = "a field's own source"
    else:
        what = f"{type(parent).__name__ if parent is not None else 'the design'}'s source"
    said = f"{what} claims a status ({status}) and cites no ledger row (R4-3, R5-3)"
    return [Problem("error", _shown(node), said)]


RELATION_FIELDS = ("fires", "joins", "within", "serves")
"""The relations a reference design's parts state, each citing its row on its own source
(``field_sources``), so the audit compares the relation's words (R5-3): a firebox's fires, an
opening's joins and serves, a part's within. A roof that crosses another names it on its
crossing, whose own fields cite their rows likewise."""


def relation_problems_(design: Design) -> list[Problem]:
    """Every relation a reference design's part states (``RELATION_FIELDS``) cites its row on its
    own source (R5-3), so a relation changed is compared with the record; a copy's inherited
    relation is its base's, and a relation not given cites its rows on its not_given."""
    out: list[Problem] = []
    for name, part in design.parts.items():
        if part.source is None:
            continue  # a part with no source is reported as such (reference_problems)
        for f in RELATION_FIELDS:
            x = getattr(part, f, None)
            if not isinstance(x, list | str) or (part.like is not None and f in part.inherited):
                continue
            own = (part.field_sources or {}).get(f)
            if own is None or not own.ledger:
                said = (
                    f"states its {f} ({', '.join(named(x))}) with no row: a relation the record "
                    f"states cites its row on its own source (field_sources.{f}, R5-3)"
                )
                out.append(Problem("error", f"{name}.{f}", said))
        crossing = getattr(part, "crosses", None)
        if crossing is not None and not (crossing.field_sources or {}).get("roof"):
            said = "crosses a roof with no row: its crossing's roof cites its row (R5-3)"
            out.append(Problem("error", f"{name}.crosses.roof", said))
    return out


def part_rows(design: Design, ledger: Ledger) -> list[Problem]:
    """The parts as ledger facts (R5-3): each part's own source, a copy's too, cites a row
    naming it (its field names <part>.source), so a part added with no row, or one copied citing
    another's, is caught; and every row naming a source (<path>.source) is cited by the source it
    names, so a part dropped or a row left behind is caught."""
    out: list[Problem] = []
    named_by: dict[str, set[str]] = {}
    for row in ledger.rows.values():
        if not row.is_fact:
            continue
        for path in row_paths(row) or []:
            named_by.setdefault(path, set()).add(row.ref)
    for name, part in design.parts.items():
        src = part.source
        if src is None or copies_of(design, f"{name}.source"):
            continue
        rows = [r for r in src.ledger or [] if r.partition("#")[0] == ledger.kiln]
        if rows and not any(r in named_by.get(f"{name}.source", set()) for r in rows):
            said = (
                f"cites no row naming it ({', '.join(rows)}): the row stating a part exists "
                f"names {name}.source in its field (R5-3)"
            )
            out.append(Problem("error", f"{name}.source", said))
    index = {_shown(n): n for n in nodes(design)}
    for variant in design.variants:
        for n in nodes(design.with_variant(variant)):
            index.setdefault(_shown(n), n)
    for path, refs in named_by.items():
        if not path.endswith(".source") or path not in index:
            continue
        s = index[path].value
        cited = set(s.ledger or []) if isinstance(s, Source) else set()
        for ref in sorted(refs - cited):
            said = (
                f"names {path}, which doesn't cite it: a row is cited by the record it names (R5-3)"
            )
            out.append(Problem("error", ref, said))
    return out


def book_pages(text: str) -> set[int]:
    """The book's pages a text cites ('p.N', 'pp.N–M', 'pp.83–4'), each page of a range."""
    out: set[int] = set()
    for m in re.finditer(r"pp?\.\s*(\d+)(?:\s*[-–]\s*(\d+))?", text):
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        if b < a and m.group(2) and len(m.group(2)) < len(m.group(1)):
            b = int(m.group(1)[: -len(m.group(2))] + m.group(2))  # 'pp.83–4'
        out.update(range(a, b + 1))
    for m in re.finditer(r"pp\.\s*\d+((?:\s*,\s*\d+\b(?!-))+)", text):  # 'pp.94, 201'
        out.update(int(n) for n in re.findall(r"\d+", m.group(1)))
    return out


def _figures(text: str) -> set[str]:
    """The figures and tables a text names, each of a list ('Figs 2-43, 2-44, 2-45')."""
    out: set[str] = set()
    for m in re.finditer(r"(Figs?|Tables?)\.?\s*(\d+-\d+(?:\s*(?:,|and)\s*\d+-\d+)*)", text):
        kind = "T" if m.group(1).startswith("T") else "F"
        out |= {f"{kind}{n}" for n in re.findall(r"\d+-\d+", m.group(2))}
    return out


READ_OFF = ("printed", "drawing", "scaled")
"""The statuses read off a page: a source and a row of these name the page the fact is on."""


def _page_row(c: _Cite, record: Record) -> list[Problem]:
    """A source's page against its row's (r5a-6): where a source read off a page (printed, drawing
    or scaled) cites a row read off one, and the row names pages of the book, the source's page is
    among them, or its figure is one the row names. A check, to read again: the page the design
    cites and the page the record found the fact on should be one. A row with no basis or not
    given names the pages of what it isn't, so it is left out."""
    v = c.node.value
    if not isinstance(v, Source):
        return []
    s = effective(c.ctx.design, v)
    page = s.get("page")
    if not isinstance(page, str) or s.get("status") not in READ_OFF:
        return []
    mine = book_pages(page)
    kiln, _, number = c.ref.partition("#")
    led = _ledger_of(record, kiln)
    row = None if isinstance(led, str) else led.rows.get(int(number))
    if not mine or row is None or row.status not in READ_OFF:
        return []
    theirs = book_pages(row.source)
    if not theirs or mine & theirs:
        return []
    if _figures(str(s.get("figure") or "")) & _figures(row.source):
        return []
    said = (
        f"cites {c.ref} on {page}, but the row found it on "
        f"{', '.join(f'p.{n}' for n in sorted(theirs))} (r5a-6): read the page again"
    )
    return [Problem("check", c.where, said)]


def _evidence_rows(design: Design, record: Record) -> list[Problem]:
    """An inference's evidence naming a ledger row (R4-2): the row is the record's, read."""
    out: list[Problem] = []
    for node in nodes(design):
        s = node.value
        if not isinstance(s, Source):
            continue
        for ref in s.evidence or []:
            if not LEDGER_REF.match(ref):
                continue
            kiln, _, number = ref.partition("#")
            led = _ledger_of(record, kiln)
            if isinstance(led, str) or int(number) not in led.rows:
                why = led if isinstance(led, str) else "it isn't a row of the ledger"
                out.append(Problem("error", _shown(node), f"is inferred from {ref}: {why}"))
    return out


def _check(c: _Cite, record: Record) -> list[Problem]:
    """One citation against its row. A block of the sources table cites none: the design is
    refused when it is read (``design.relation_problems``)."""
    where, ref = c.where, c.ref
    kiln, _, number = ref.partition("#")
    led = _ledger_of(record, kiln)
    if isinstance(led, str):
        return [Problem("error", where, f"cites {ref}: {led}")]
    row = led.rows.get(int(number))
    if row is None:
        said = [p for p in led.problems if p.startswith(f"row {number}:")]
        why = f": {'; '.join(said)}" if said else ""
        return [Problem("error", where, f"cites {ref}, which isn't a row of the ledger{why}")]
    if row.extra:
        said = f"cites {ref}, an extra: a prototype value no row of the record supports"
        return [Problem("error", where, said)]
    if row.value is None or row.known_status is None:
        said = f"cites {ref}, a row the reader can't read: {row.unread}; compare it by hand"
        return [Problem("check", where, said)]
    head = f"cites {ref} ({row.fact})"
    v, parent = c.node.value, c.node.parent
    if isinstance(parent, NotModelled) and c.node.field == "source":
        return []  # the fact left out: cited, and nothing of the design's to compare
    if isinstance(parent, Missing) and c.node.field == "source":
        if row.value.kind == "not_given" or row.status in NOT_GIVEN_ROWS:
            return []
        return [
            Problem("check", where, f"{head}: the row gives {row.written}; the gap's part isn't")
        ]
    if isinstance(v, NotGiven | Question):
        # a face, a relation or a lining not given (final-fixes 15), or the owner's question a row
        # records, its answer not given
        found: list[Problem] = []
        mine = "it is not given" if isinstance(v, NotGiven) else "it asks the owner"
        if _verdict(row, _Got("not_given", mine), None)[0] != "same":
            said = f"{head}: the row gives {row.written}; {mine}"
            found.append(Problem("error", where, said))
        if row.status != "not_given" and row.status not in NOT_GIVEN_ROWS:
            said = f"{head}: the row's status is {row.status}, its not_given"
            found.append(Problem("error", where, said))
        return found
    if isinstance(v, Sourced) and v.readings is not None:
        return [
            Problem(
                "check",
                where,
                f"{head}, a value with readings: cite each reading's row on the reading (a fact "
                "read two ways is two rows)",
            )
        ]
    out: list[Problem] = []
    value = _value_problem(c, row, head)
    if value is not None:
        out.append(value)
    status = _status_problem(c, row, head)
    if status is not None:
        out.append(status)
    return out


def _status_problem(c: _Cite, row: Row, head: str) -> Problem | None:
    v, parent = c.node.value, c.node.parent
    if isinstance(v, Valued) and v.solve is not None:
        return None
    lent = False
    if (isinstance(v, Valued) and v.not_given is not None) or (
        isinstance(parent, Offset) and c.node.field == "source" and parent.not_given is not None
    ):
        mine = "not_given"
    else:
        assert isinstance(v, Source)
        s = effective(c.ctx.design, v)
        mine, lent = str(s.get("status", "user")), s.get("borrowed") is not None
    if mine == row.status or (mine == "not_given" and row.status in NOT_GIVEN_ROWS):
        return None
    if row.status == "borrowed" and mine == "assumed" and lent:
        return None  # a borrowed value: assumed, its basis the value it borrows (A1, A4)
    return Problem("error", c.where, f"{head}: the row's status is {row.status}, its {mine}")


def _value_problem(c: _Cite, row: Row, head: str) -> Problem | None:
    try:
        gots, kind = _gots(c)
    except (NotGivenError, ValueError) as e:
        return Problem("check", c.where, f"{head}: its value can't be worked out to compare ({e})")
    if not gots:
        return None  # a part's, a stage's or a table's source: its status alone is compared
    verdicts = [(*_verdict(row, g, kind), g) for g in gots]
    if any(v == "same" for v, _, _ in verdicts):
        return None
    level = "check" if any(v == "near" for v, _, _ in verdicts) else "error"
    assert row.value is not None
    end = row.value.least if row.value.least is not None else row.value.most
    unit = end.units if isinstance(end, pint.Quantity) else None
    said = "; ".join(_described(g, unit) for _, _, g in verdicts)
    notes = sorted({n for _, n, _ in verdicts if n})
    why = f" ({'; '.join(notes)})" if notes else ""
    return Problem(level, c.where, f"{head}: the row gives {row.written}; {said}{why}")


# ---- what a citing record gives ----------------------------------------------------------------


def _band(q: Q, said: str, *, distance: bool = False, claims: bool = False) -> _Got:
    """A worked band, its point its nominal (R5-4); ``claims`` where the design writes that
    nominal on the value itself (a band as written, a constant's). It is the band over its
    inputs' joint corners, as a record works a band out by hand (``Q.corners``): the sound band
    the interval arithmetic gives may be a little wider."""
    s = q.corners()
    lo = None if math.isinf(float(s.lo.magnitude)) else s.lo
    hi = None if math.isinf(float(s.hi.magnitude)) else s.hi
    point = s.point if s.point is not None and math.isfinite(float(s.point.magnitude)) else None
    return _Got("band", said, lo, hi, distance=distance, nominal=point, claims=claims)


def _claims(v: Valued[Any] | Constant | None) -> bool:
    """Whether a value writes a nominal resting on its band's row (R5-4): one with its own source
    citing a row is compared through that row."""
    if v is None or v.nominal is None:
        return False
    if isinstance(v, Valued) and (v.derive is not None or v.same_as is not None):
        return False
    own = v.nominal_source
    return own is None or not own.ledger


def _on(on: str) -> str:
    return f" (on {on})" if on else ""


def _gots(c: _Cite) -> tuple[list[_Got], Any]:
    """What a citation's node gives, and the kind of its field: a value's value; a position's
    distance and place; a datum's place; nothing for any other source (a part's, a stage's)."""
    ctx, node, v = c.ctx, c.node, c.node.value
    own = _own_source_got(node)
    if own is not None:
        return own
    if isinstance(v, Constant):
        q = ctx.resolver.constant(v, node.path)
        return [_band(q, "the constant is", claims=_claims(v))], None
    if isinstance(v, Valued):
        offset = _offset_of(ctx, node)
        if offset is not None:
            return _position(ctx, offset, v), Length
        return _value(ctx, node, v, kind_of(v), directed=_directed(ctx, node)), kind_of(v)
    # a position's or a datum's own source: its place, the distance's nominal its own citation's
    if isinstance(node.parent, Offset) and node.field == "source":
        return _position(ctx, node.parent, None, claims=False), Length
    if isinstance(node.parent, Datum) and node.field == "source":  # its distance and place (R5-3)
        return _position(ctx, node.parent.at, None, claims=False), Length
    return [], None  # a part's, a surface's, a stage's source: its status alone is compared


def _own_source_got(node: Node) -> tuple[list[_Got], Any] | None:
    """What a qualifier's own source (``faces_source``, an end's in ``ends_source``) or a plain
    field's (``field_sources``) gives: the qualifier's or the field's words, to compare with its
    row (final-fixes items 4 and 5); None for any other source."""
    parent, key = node.parent, node.path.rsplit(".", 1)[-1]
    if isinstance(parent, Valued) and node.field == "faces_source":
        return [_Got("word", "its faces are", words=frozenset({str(parent.faces)}))], None
    if isinstance(parent, Valued | Constant) and node.field == "nominal_source":  # R5-3
        return [_Got("band", "its nominal is", parent.nominal, parent.nominal)], None
    if isinstance(parent, Valued) and node.field == "input_source":  # R5-9
        return [_Got("word", "its input is", words=frozenset({str(parent.input)}))], None
    if isinstance(parent, Range) and node.field == "source":
        return [_Got("band", "its accepted range is", parent.least, parent.most)], None
    if isinstance(parent, Follows) and node.field == "source":
        return [_Got("word", "it follows", words=frozenset({parent.design}))], None
    if isinstance(parent, Valued) and node.field == "ends_source":
        named = (parent.ends or {}).get(key)
        return [_Got("word", f"its {key} end is", words=frozenset({str(named)}))], None
    if not (isinstance(parent, FieldSourced) and node.field == "field_sources"):
        return None
    fields = type(parent).model_fields
    name = key if key in fields else next((n for n, f in fields.items() if f.alias == key), key)
    info = fields.get(name)
    kind = _given_kind(field_type(info)) if info is not None else None
    return [_point(getattr(parent, name, None), kind, (), f"its {key} is")], kind


def _given_kind(kind: Any) -> Any:
    """A plain field's kind as given: ``X | None`` is X (a moment's ``at``, a Duration)."""
    if get_origin(kind) in (Union, UnionType):
        given = [a for a in get_args(kind) if a is not type(None)]
        if len(given) == 1:
            return given[0]
    return kind


def _directed(ctx: _Context, node: Node) -> bool:
    """Whether a value is a length whose sign is its direction: its field takes a distance or a
    pitch (its type's ``Takes``, A2), so a row giving its size agrees in either sign."""
    n = node
    if isinstance(n.value, Reading) and n.parent is not None:
        n = ctx.index.get(id(n.parent), n)
    if n.parent is None:
        return False
    info = type(n.parent).model_fields.get(n.field)
    if info is None:
        return False
    takes = takes_of(info.annotation)
    if takes is None:
        takes = next((m for m in info.metadata if isinstance(m, Takes)), None)
    return takes is not None and takes.kind in ("distance", "pitch")


def _offset_of(ctx: _Context, node: Node) -> Offset | None:
    """The position whose distance a value is (``by``, or one of its readings), or None."""
    if node.field == "by" and isinstance(node.parent, Offset):
        return node.parent
    if isinstance(node.value, Reading) and node.parent is not None:
        up = ctx.index.get(id(node.parent))
        if up is not None and up.field == "by" and isinstance(up.parent, Offset):
            return up.parent
    return None


def _position(
    ctx: _Context, o: Offset, cited: Valued[Any] | None, *, claims: bool = True
) -> list[_Got]:
    """A position's distance from its datum (the cited reading's, where a reading cites), from
    each datum that datum rests on, and its place in the frame; ``claims`` where the citation is
    the distance's own, so its nominal rests on the row (R5-4)."""
    if o.not_given is not None:
        return [_Got("not_given", "its place is not given")]
    dist = cited if cited is not None else o.by
    if dist is not None and dist.not_given is not None:
        return [_Got("not_given", f"its distance from {o.from_} is not given")]
    if dist is not None and dist.solve is not None:
        return [_Got("solved", "the tool finds it on each run")]
    r = ctx.resolver
    onode = ctx.index.get(id(o))
    where = onode.path if onode is not None else "the position"
    datum = cited.from_ if isinstance(cited, Reading) and cited.from_ else o.from_
    out: list[_Got] = []
    claims = claims and _claims(dist)  # a sum the distance is in carries its nominal's claim
    if dist is None:
        zero = Q_(0.0, "inch")
        out.append(_Got("band", f"its distance from {datum} is", zero, zero, distance=True))
    else:
        for on, q in r.each(working(dist, f"{where}.by")).items():
            said = f"its distance from {datum} is{_on(on)}"
            out.append(_band(q, said, distance=True, claims=claims))
    out += _chain(ctx, datum, dist, f"{where}.by", claims=claims)
    if onode is None:
        return out
    try:
        axis = axis_of(onode.field, onode.parent)
        if isinstance(cited, Reading):
            if cited.measured not in (None, "level", "plumb"):
                return out
            base = r.position(cited.from_ or o.from_, axis, where, o.at_x)
            q = add(base, r.value(cited, where))
            out.append(_band(q, "its place in the frame is", claims=claims))
        else:
            worked = r.each(lambda rr: rr.coord(o, axis, where))
            out += [
                _band(q, f"its place in the frame is{_on(on)}", claims=claims)
                for on, q in worked.items()
            ]
    except NotGivenError, ValueError:
        pass  # a place the design doesn't give, or can't work out: its distance alone
    return out


def _chain(
    ctx: _Context, datum: str, dist: Valued[Any] | None, where: str, *, claims: bool = False
) -> list[_Got]:
    """A position's distance from each datum its datum rests on, the distances along the way
    added (R5-4): a row giving a sill's height over the floor agrees with a sill placed from the
    springing that is placed from the floor. It stops at a place not given, or one solved."""
    d = ctx.design
    steps: list[tuple[Valued[Any], str]] = [] if dist is None else [(dist, where)]
    out: list[_Got] = []
    seen: set[str] = set()
    while datum in d.datums and datum not in seen:
        seen.add(datum)
        at = d.datums[datum].at
        by = at.by
        if at.not_given is not None or (by is not None and (by.not_given or by.solve)):
            break
        if by is not None:
            steps.append((by, f"datums.{datum}.at.by"))
        datum = at.from_
        if datum == "origin" or not steps:
            continue  # the origin's: the place in the frame says it

        def total(r: Resolver, ways: tuple[tuple[Valued[Any], str], ...] = tuple(steps)) -> Q:
            q = r.value(ways[0][0], ways[0][1])
            for v, path in ways[1:]:
                q = add(q, r.value(v, path))
            return q

        try:
            worked = ctx.resolver.each(total)
        except NotGivenError, ValueError:
            break
        out += [
            _band(q, f"its distance from {datum} is{_on(on)}", distance=True, claims=claims)
            for on, q in worked.items()
        ]
    return out


def _value(
    ctx: _Context, node: Node, v: Valued[Any], kind: Any, *, directed: bool = False
) -> list[_Got]:
    """A value as written, or worked out where it is derived or the same as another."""
    if v.not_given is not None:
        return [_Got("not_given", "the value is not given")]
    if v.solve is not None:
        return [_Got("solved", "the tool finds it on each run")]
    printed = effective(ctx.design, v).get("printed")
    texts = (printed,) if isinstance(printed, str) else ()
    if v.derive is not None or (v.same_as is not None and dimension_of(kind) is not None):
        worked = ctx.resolver.each(working(v, node.path))
        return [_band(q, f"it works out{_on(on)}", distance=directed) for on, q in worked.items()]
    if v.same_as is not None:
        return [_point(_same(ctx, v), kind, texts, f"it is the same as {v.same_as}:")]
    if v.value is not None:
        return [_point(v.value, kind, texts, "the value is", directed=directed)]
    said = "the value is"
    nominal, claims = v.nominal, _claims(v)
    return [_Got("band", said, v.least, v.most, distance=directed, nominal=nominal, claims=claims)]


def _same(ctx: _Context, v: Valued[Any], depth: int = 0) -> object:
    """What a value of words is the same as, followed to a value as written."""
    assert v.same_as is not None
    found, _, _ = ctx.resolver.find(v.same_as)
    if isinstance(found, Sourced):
        found = found.taken  # pyright: ignore[reportUnknownMemberType]
    if not isinstance(found, Valued):
        raise ValueError(f"{v.same_as} isn't a value")
    if found.same_as is not None and depth < 32:
        return _same(ctx, found, depth + 1)  # pyright: ignore[reportUnknownArgumentType]
    return found.value  # pyright: ignore[reportUnknownMemberType]


def _point(
    x: object, kind: Any, texts: tuple[str, ...], said: str, *, directed: bool = False
) -> _Got:
    if isinstance(x, pint.Quantity) or (isinstance(x, int | float) and not isinstance(x, bool)):
        return _Got("band", said, x, x, distance=directed)
    if isinstance(x, str) and is_cone(kind):
        return _Got("band", said, x, x)
    if isinstance(x, bool):
        return _Got("word", said, words=frozenset({str(x).lower()}))
    if isinstance(x, list):
        return _Got("word", said, words=frozenset(str(i) for i in x))  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    return _Got("word", said, words=frozenset({str(x)}), texts=(str(x), *texts))


def _in(x: object, unit: Any) -> object:
    """A quantity in the row's unit, where it is of the row's kind (an angle only as an angle)."""
    if not isinstance(x, pint.Quantity) or unit is None:
        return x
    row = Q_(1.0, unit)
    if x.dimensionality != row.dimensionality or is_angle(x) != is_angle(row):
        return x
    return x.to(unit)


def _shown_end(x: object) -> str:
    if x is None:
        return ""
    if isinstance(x, pint.Quantity):
        return f"{float(x.magnitude):.6g} {x.units:~}".strip()
    if isinstance(x, float):
        return f"{x:.6g}"
    return str(x)


def _described(g: _Got, unit: Any = None) -> str:
    """What a citation gives, for a reader: its band's ends in the row's unit."""
    if g.shape == "band":
        lo_q, hi_q = _in(g.lo, unit), _in(g.hi, unit)
        lo, hi = _shown_end(lo_q), _shown_end(hi_q)
        if lo == hi:
            return f"{g.said} {lo}"
        units = f" {hi_q.units:~}" if isinstance(hi_q, pint.Quantity) else ""
        lo = lo.removesuffix(units) if units and lo else lo
        nominal = _shown_end(_in(g.nominal, unit)) if g.nominal is not None else ""
        return f"{g.said} {lo}..{hi}" + (f" ~{nominal}" if nominal else "")
    if g.shape == "word":
        return f"{g.said} {', '.join(sorted(g.words))}"
    return g.said


# ---- a row against what a citation gives -------------------------------------------------------


def _verdict(row: Row, got: _Got, kind: Any) -> tuple[Verdict, str]:
    v = row.value
    assert v is not None
    if v.kind == "extra":
        return "apart", "the row is an extra's: the record holds no value for it"
    if v.kind == "not_given":
        if got.shape in ("not_given", "solved"):
            return "same", ""
        return "apart", "the row says the book doesn't give it"
    if got.shape == "not_given":
        return ("same", "") if row.status in NOT_GIVEN_ROWS else ("apart", "")
    if got.shape == "solved":
        return "near", "the tool finds it on each run"
    try:
        if v.kind in ("quantity", "ratio", "count"):
            verdict = _number_verdict(v, got, kind)
        elif v.kind == "cone":
            verdict = _cone_verdict(v, got)
        elif v.kind in ("word", "words"):
            verdict = _words_verdict(v, got)
        else:
            return _text_verdict(v, got), ""
    except _Apart as e:
        return "apart", str(e)
    if verdict == "near":  # overlapping its row isn't agreeing with it (R5-4)
        return "apart", OVERLAP
    return verdict, ""


OVERLAP = "it overlaps the row, but isn't the same within the row's rounding (R5-4)"
"""Why a value that overlaps its row is an error, as one apart from it is (R5-4): a band end
mistyped, a words value missing a word, a count one out."""


def _nominal_problem(v: Value, got: _Got, held: tuple[float, float] | None, m: float | None) -> str:
    """Why a band's nominal disagrees with its row's (R5-4), or '' where it agrees: the row's
    printed nominal is the design's, and where the row gives none the design writes none. ``m``
    is the design's nominal in the row's unit, ``held`` the range the row's holds."""
    mine = _shown_end(got.nominal)
    if v.nominal is None:
        if got.claims and got.nominal is not None:
            return (
                f"the row gives no nominal; the design's is {mine}: where the row has none, the "
                "design has none (R5-4)"
            )
        return ""
    theirs = _shown_end(v.nominal)
    if got.nominal is None:
        return f"the row's nominal is {theirs}; the design gives none (R5-4)"
    if isinstance(v.nominal, str):  # a cone
        same = got.nominal == v.nominal
    else:
        same = m is not None and held is not None and held[0] <= m <= held[1]
    return "" if same else f"its nominal is {mine}, the row's {theirs} (R5-4)"


def _whole_numbers(kind: Any) -> bool:
    """Whether a field's kind is a closed list of whole numbers (a supply's phase, 1 or 3), so a
    count row is compared with it as a number (R5-9)."""
    args = get_args(kind)
    return (
        get_origin(kind) is Literal
        and bool(args)
        and all(isinstance(a, int) and not isinstance(a, bool) for a in args)
    )


def _takes(kind: Any) -> str:
    dim = dimension_of(kind)
    if dim is not None:
        return f"a {dim[1]}"
    if is_cone(kind):
        return "a cone"
    if kind in (int, float):
        return "a number"
    return "words"


def _ends(v: Value, kind: Any) -> _Ends:
    """The row's ends as the ranges they hold, converted to the citing value's field."""
    loose = kind is None or kind is Any
    if v.kind == "count":
        if not (loose or kind in (int, float) or _whole_numbers(kind)):
            raise _Apart(f"the row gives a count; its field takes {_takes(kind)}")

        def count(n: object) -> tuple[float, float] | None:
            if not isinstance(n, int):
                return None
            t = 1e-9 * max(1.0, float(n))  # a count is exact, however many (R5-4)
            return (n - t, n + t)

        return _Ends(None, count(v.least), count(v.most), size=True, nominal=count(v.nominal))
    q = v.least if isinstance(v.least, pint.Quantity) else v.most
    assert isinstance(q, pint.Quantity)
    dim = None if loose else dimension_of(kind)
    tan_of = dim == ("ratio", "ratio") and is_angle(q)
    plain = kind in (int, float) and q.dimensionless  # a plain number's row, 0.85 (R5-10)
    if not loose and not tan_of and not plain:
        if dim is None:
            raise _Apart(f"the row gives a quantity; its field takes {_takes(kind)}")
        if not fits_kind(kind, q):
            raise _Apart(f"the row's {v.written} isn't a value its field takes ({_takes(kind)})")
    unit = ureg.percent if tan_of else q.units

    def held(end: object, places: int) -> tuple[float, float] | None:
        if not isinstance(end, pint.Quantity):
            return None
        b = float(end.magnitude)
        t = tolerance(b, places)
        if not tan_of:
            return (b - t, b + t)
        a, z = (100 * math.tan(Q_(x, end.units).to("radian").magnitude) for x in (b - t, b + t))
        return (min(a, z), max(a, z))

    ends = [e for e in (v.least, v.most) if isinstance(e, pint.Quantity)]
    size = all(float(e.magnitude) >= 0 for e in ends)
    nominal = held(v.nominal, v.nominal_places)
    return _Ends(unit, held(v.least, v.places[0]), held(v.most, v.places[1]), size, nominal)


def _magnitude(x: object, unit: Any) -> float | None:
    """A citing value's end in the row's unit, None where it is left out or open."""
    if x is None:
        return None
    if isinstance(x, pint.Quantity):
        try:
            m = float(x.to(unit if unit is not None else "").magnitude)
        except pint.DimensionalityError:
            raise _Apart(f"the value is in {x.units:~}, not of the row's kind") from None
        return None if math.isinf(m) else m
    if isinstance(x, bool) or not isinstance(x, int | float):
        raise _Apart("the value isn't a number")
    if unit is not None and not Q_(1.0, unit).dimensionless:
        raise _Apart("the value is a plain number, the row's a quantity")
    return float(Q_(float(x), "").to(unit).magnitude) if unit is not None else float(x)


def _within(ends: _Ends, lo: float | None, hi: float | None) -> Verdict:
    def holds(x: float | None, held: tuple[float, float] | None) -> bool:
        if x is None or held is None:
            return x is None and held is None
        return held[0] <= x <= held[1]

    if holds(lo, ends.least) and holds(hi, ends.most):
        return "same"
    r_lo = -math.inf if ends.least is None else ends.least[0]
    r_hi = math.inf if ends.most is None else ends.most[1]
    d_lo = -math.inf if lo is None else lo
    d_hi = math.inf if hi is None else hi
    return "near" if d_lo <= r_hi and r_lo <= d_hi else "apart"


_ORDER: dict[Verdict, int] = {"same": 0, "near": 1, "apart": 2}


def _number_verdict(v: Value, got: _Got, kind: Any) -> Verdict:
    """A number's band, and its nominal where either gives one (R5-4); a distance giving the
    row's size in the other sign is read flipped, its nominal with it."""
    if got.shape != "band" or isinstance(got.lo, str) or isinstance(got.hi, str):
        raise _Apart(f"the row gives a number; its field takes {_takes(kind)}")
    ends = _ends(v, kind)
    lo, hi = _magnitude(got.lo, ends.unit), _magnitude(got.hi, ends.unit)
    point = None if isinstance(got.nominal, str) else _magnitude(got.nominal, ends.unit)
    verdict = _within(ends, lo, hi)
    flip = got.distance and ends.size and hi is not None and hi <= 0
    if verdict != "same" and flip:
        assert hi is not None
        flipped = _within(ends, -hi, None if lo is None else -lo)
        if _ORDER[flipped] < _ORDER[verdict]:
            verdict, point = flipped, None if point is None else -point
    if verdict == "same":
        why = _nominal_problem(v, got, ends.nominal, point)
        if why:
            raise _Apart(why)
    return verdict


def _cone_verdict(v: Value, got: _Got) -> Verdict:
    lo, hi = got.lo, got.hi
    if got.shape != "band" or not (isinstance(lo, str) or isinstance(hi, str)):
        raise _Apart("the row gives a cone; the value isn't one")
    if (lo, hi) == (v.least, v.most):
        why = _nominal_problem(v, got, None, None)
        if why:
            raise _Apart(why)
        return "same"

    def order(x: object, missing: float) -> float:
        return float(cone_order(x)) if isinstance(x, str) else missing

    r = (order(v.least, -math.inf), order(v.most, math.inf))
    d = (order(lo, -math.inf), order(hi, math.inf))
    return "near" if d[0] <= r[1] and r[0] <= d[1] else "apart"


def _words_verdict(v: Value, got: _Got) -> Verdict:
    if got.shape != "word":
        raise _Apart("the row gives words; the value is a number")
    want = frozenset(v.words)
    if want == got.words:
        return "same"
    return "near" if want & got.words else "apart"


def _plain(text: str) -> str:
    quotes = {"’": "'", "‘": "'", "“": '"', "”": '"'}
    for a, b in quotes.items():
        text = text.replace(a, b)
    return " ".join(text.split()).rstrip(".").lower()


def _text_verdict(v: Value, got: _Got) -> Verdict:
    """A text row: the value's words or its printed words; words for people that differ are read
    again (near), never refused."""
    if got.shape != "word":
        raise _Apart("the row gives words; the value is a number")
    want = _plain(v.words[0])
    return "same" if any(_plain(t) == want for t in (*got.texts, *got.words)) else "near"


__all__ = [
    "BOOK_PAGES",
    "NOT_GIVEN_ROWS",
    "ROUNDING",
    "Problem",
    "Record",
    "also",
    "audit",
    "conflict_ids",
    "conflict_problems",
    "ledger_problems",
    "load_record",
    "tolerance",
]
