"""Reading designs in the format of ADR 0018 from YAML.

The reader is strict where YAML is loose, so that what the file says is what the design reads. It
reads YAML 1.2's core schema, not PyYAML's YAML 1.1:

- booleans are ``true`` and ``false`` only (YAML 1.1 also reads on, off, yes and no, so a key
  ``on`` would become True); integers are decimal, ``0o`` octal or ``0x`` hex (YAML 1.1 reads
  ``010`` as 8 and the base-60 ``5:12`` as 312); floats are YAML 1.2's; there are no timestamps
  (a date is a date because its field says so);
- an unquoted ``a:b`` is refused (quote a ratio: ``'5:12'``);
- a null is refused anywhere: a value left out is left out, and one the book doesn't give is
  written ``not_given``; so an entry with no value in a flow mapping (``{printed: 4' 6", wide}``),
  which is almost always a comma inside an unquoted value splitting it, is refused too;
- a key written twice in one mapping is refused (YAML keeps the last silently);
- anchors, aliases and merge keys (``&a``, ``*a``, ``<<:``) are refused: a part copies another
  with ``like``, a value is another's with ``same_as``, a source or an owner's answer is cited by
  its key (``src``, ``owner``), so nothing is written twice and the copy can't drift.

A design read from its file (``load``) is read with the designs beside it: the one it follows is
worked in under its own values, and each value it borrows from one of them is checked there
(``follows.py``, A4). A user's design read is checked as A1 asks in user mode, every value that
claims a status against what its status needs; what is found is the design's ``problems``, never a
refusal (``sources.user_problems``).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode

from kilndesigner.design2.design import Design
from kilndesigner.design2.follows import borrowed_problems, link, merged, own_paths
from kilndesigner.design2.sources import user_problems

_BOOL = "tag:yaml.org,2002:bool"
_INT = "tag:yaml.org,2002:int"
_FLOAT = "tag:yaml.org,2002:float"
_NULL = "tag:yaml.org,2002:null"
_STR = "tag:yaml.org,2002:str"
_RATIO = re.compile(r"^[-+]?[0-9]+(?:\.[0-9]*)?:[0-9]+(?:\.[0-9]*)?$")
_SAFE_SIBLING_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class DesignFileError(ValueError):
    """A design file YAML reads differently from the way it is written."""


def resolve_sibling_yaml(folder: Path, name: str, *, relation: str = "follows") -> Path:
    """Resolve a sibling ``<name>.yaml`` strictly inside ``folder``, blocking traversal."""
    if not _SAFE_SIBLING_NAME.match(name) or ".." in name:
        raise DesignFileError(f"invalid {relation} design name {name!r}")
    base = folder.resolve()
    candidate = (folder / f"{name}.yaml").resolve()
    if not candidate.is_relative_to(base) or candidate.parent != base:
        raise DesignFileError(f"invalid {relation} design name {name!r}")
    return candidate


def safe_sibling_yaml(folder: Path, name: str) -> Path | None:
    """Return a sibling ``<name>.yaml`` strictly inside ``folder`` if valid and existing."""
    try:
        candidate = resolve_sibling_yaml(folder, name)
    except DesignFileError, OSError:
        return None
    return candidate if candidate.is_file() else None


class _Loader(yaml.SafeLoader):
    """YAML 1.2's core schema, read strictly (see the module's docstring)."""

    def compose_node(self, parent: Node | None, index: object) -> Node | None:  # type: ignore[override]
        if self.check_event(yaml.AliasEvent):
            event = self.peek_event()
            raise DesignFileError(
                f"line {event.start_mark.line + 1}: an alias (*{getattr(event, 'anchor', '')}): "
                "write the value, or cite it (same_as, like, src, owner)"
            )
        event = self.peek_event()
        anchor = getattr(event, "anchor", None)
        if anchor is not None:
            raise DesignFileError(
                f"line {event.start_mark.line + 1}: an anchor (&{anchor}): copy a part with "
                "like, a value with same_as, a source with src, an answer with owner"
            )
        node = super().compose_node(parent, index)  # type: ignore[misc]
        if isinstance(node, ScalarNode):
            line = node.start_mark.line + 1
            if node.tag == _NULL:
                raise DesignFileError(
                    f"line {line}: a null: leave the field out, or write not_given (in a flow "
                    "mapping, a comma inside an unquoted value splits it there: quote the value)"
                )
            if node.style is None and node.tag == _STR and _RATIO.match(node.value):
                raise DesignFileError(f"line {line}: {node.value} unquoted: quote a ratio: '5:12'")
        return node

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Any, Any]:  # type: ignore[override]
        seen: set[object] = set()
        for key_node, _ in node.value:
            merge = (
                isinstance(key_node, ScalarNode) and key_node.value == "<<" and not key_node.style
            )
            if merge or key_node.tag == "tag:yaml.org,2002:merge":
                raise DesignFileError(
                    f"line {key_node.start_mark.line + 1}: a merge key (<<): copy a part with like"
                )
            key = self.construct_object(key_node, deep=True)  # type: ignore[no-untyped-call]
            if key in seen:
                raise DesignFileError(
                    f"line {key_node.start_mark.line + 1}: {key!r} is written twice in one mapping"
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


# YAML 1.2's core schema in place of PyYAML's YAML 1.1 resolvers.
_Loader.yaml_implicit_resolvers = {}
_Loader.add_implicit_resolver(
    _BOOL, re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF")
)
_Loader.add_implicit_resolver(
    _INT, re.compile(r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$"), list("-+0123456789")
)
_Loader.add_implicit_resolver(
    _FLOAT,
    re.compile(
        r"^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
        r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$"
    ),
    list("-+.0123456789"),
)
_Loader.add_implicit_resolver(_NULL, re.compile(r"^(?:~|null|Null|NULL|)$"), ["~", "n", "N", ""])


def _int(loader: yaml.SafeLoader, node: Node) -> int:
    text = str(loader.construct_scalar(node))  # type: ignore[arg-type]
    if text.startswith("0o"):
        return int(text[2:], 8)
    if text.startswith("0x"):
        return int(text[2:], 16)
    return int(text)


_Loader.add_constructor(_INT, _int)


def read_yaml(text: str) -> Any:
    """YAML 1.2's core schema, read strictly (see the module's docstring)."""
    return yaml.load(text, Loader=_Loader)


def worked_in(data: Any, folder: Path | None, busy: tuple[str, ...] = ()) -> Any:
    """A design's data with the design it follows (A4), read from beside it, worked in under its
    own values; read alone (no folder), as written."""
    found = link(data) if isinstance(data, dict) else None
    if found is None or folder is None:
        return data
    name, drop = found
    if name in busy:
        raise ValueError(f"it follows {name}, which follows it round: {' → '.join([*busy, name])}")
    file = resolve_sibling_yaml(folder, name, relation="follows")
    if not file.is_file():
        raise ValueError(f"it follows {name}, which isn't a design beside it ({name}.yaml)")
    base = worked_in(read_yaml(file.read_text(encoding="utf-8")), folder, (*busy, name))
    return merged(base, data, name, drop)  # pyright: ignore[reportUnknownArgumentType]


def _read(text: str, folder: Path | None, *, lent: bool) -> Design:
    raw = read_yaml(text)
    data = worked_in(raw, folder)
    d = Design.model_validate(data).read_from(folder)
    if folder is not None and isinstance(raw, dict) and link(raw) is not None:  # pyright: ignore[reportUnknownArgumentType]
        d.owning(own_paths(raw, data))  # pyright: ignore[reportUnknownArgumentType]
    if folder is not None and lent:
        problems = borrowed_problems(d, _beside(folder))
        if problems:
            raise ValueError("; ".join(problems))
    return d.found(user_problems(d))  # A1 in user mode: found, never refused (Design.problems)


def _beside(folder: Path) -> Callable[[str], Design | None]:
    """The designs beside one, by name, each read once (its own borrowed values are checked when
    it is read itself, so two designs borrowing from each other don't read each other round)."""
    cache: dict[str, Design | None] = {}

    def other(name: str) -> Design | None:
        if name not in cache:
            file = resolve_sibling_yaml(folder, name, relation="borrowed")
            cache[name] = (
                _read(file.read_text(encoding="utf-8"), folder, lent=False)
                if file.is_file()
                else None
            )
        return cache[name]

    return other


def parse(text: str, folder: str | Path | None = None) -> Design:
    """A design from its text. ``folder``: where the designs beside it are, the designs it follows
    and borrows from (A4); read alone, a design that follows another is read as written and its
    borrowed values' links don't resolve."""
    return _read(text, None if folder is None else Path(folder), lent=True)


def load(path: str | Path) -> Design:
    """A design from its file, the designs beside it the ones it follows and borrows from."""
    file = Path(path)
    return parse(file.read_text(encoding="utf-8"), file.parent)
