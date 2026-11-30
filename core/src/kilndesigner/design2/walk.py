"""Walking a design's record: every model node, with its path and the field it sits in.

A path is written one way everywhere in a design (derivations, same_as, variants, questions,
facts): its first name is a part's, a datum's or a field of the design ('firing', 'site',
'climb'); then the names as the YAML writes them (``in``, ``from``, ``is``), dots between, ``[i]``
for a list's item counted from 0, and ``#id`` for one of a value's readings:
``chamber-1.floor.stretches.front.z``, ``door.in.part``, ``firing.log[2].temperature``,
``firebox.width#fig-8-11``.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from pydantic import BaseModel

ROOTS = frozenset({"parts", "datums"})
"""The design's fields whose keys begin a path themselves: a part's or a datum's name."""


@dataclass(frozen=True)
class Node:
    path: str
    """Where it is: 'chamber-1.floor.stretches.trough.z'."""
    field: str
    """The field it sits in (for a dict's or a list's item, the dict's or list's field)."""
    value: BaseModel
    parent: BaseModel | None


_WRITTEN: dict[type[BaseModel], tuple[tuple[str, str], ...]] = {}
"""Each model class's fields in order, with the name the YAML writes each by: worked out once a
class (a walk visits every field of every node, many times over a design)."""


def _fields(cls: type[BaseModel]) -> tuple[tuple[str, str], ...]:
    found = _WRITTEN.get(cls)
    if found is None:
        found = _WRITTEN[cls] = tuple(
            (name, info.alias or name) for name, info in cls.model_fields.items()
        )
    return found


def written(model: BaseModel, name: str) -> str:
    """A field's name as the YAML writes it: its alias, or its own name."""
    return dict(_fields(type(model))).get(name, name)


def nodes(
    model: BaseModel, path: str = "", field: str = "", parent: BaseModel | None = None
) -> Iterator[Node]:
    """Every model node under ``model``, itself first, depth first in field order."""
    yield Node(path, field, model, parent)
    for name, key in _fields(type(model)):
        child: object = getattr(model, name)
        if not path and name in ROOTS and isinstance(child, dict):
            for item_key, item in child.items():
                yield from _children(item, str(item_key), name, model)
            continue
        yield from _children(child, f"{path}.{key}" if path else key, name, model)


def _children(value: object, path: str, field: str, parent: BaseModel) -> Iterator[Node]:
    if isinstance(value, BaseModel):
        yield from nodes(value, path, field, parent)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from _children(item, f"{path}[{i}]", field, parent)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _children(item, f"{path}.{key}", field, parent)
