"""The resolved model of a kiln: complete, and honest about where each value comes from.

A record of a kiln may have gaps; a kiln that is drawn, counted and fired can't. So every value
here is given, and says which of two things it is: read from a source (``source``, a key of the
file's ``sources``), or a labelled choice made where no source gives it (``choice``, the reason).
What the maker prints of the finished kiln (``printed``) is never an input: the model is checked
against it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from kilndesigner.units import Quantity, parse_quantity, si


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Value(Strict):
    """One value with its basis: exactly one of a source's key and a choice's reason."""

    value: str | int | float
    source: str | None = None
    choice: str | None = None

    @model_validator(mode="after")
    def _one_basis(self) -> Value:
        if (self.source is None) == (self.choice is None):
            raise ValueError(f"{self.value!r} needs exactly one of 'source' and 'choice'")
        return self

    def quantity(self, dimension: str) -> Quantity:
        return parse_quantity(str(self.value), dimension)

    def metres(self) -> float:
        return si(self.quantity("[length]"), "m")

    def kelvin(self) -> float:
        return si(self.quantity("[temperature]"), "K")

    def number(self) -> float:
        return float(self.value)

    def count(self) -> int:
        if not isinstance(self.value, int):
            raise ValueError(f"{self.value!r} is not a whole number")
        return self.value

    def text(self) -> str:
        return str(self.value)


class Resolved(Strict):
    """A resolved kiln of any kind: sections of values, and the sources those values name. A
    kind adds its own ``kind`` and its sections."""

    schema_version: Literal[3]
    name: str
    sources: dict[str, str]

    @model_validator(mode="after")
    def _sources_exist(self) -> Self:
        for path, value in self.values():
            if value.source is not None and value.source not in self.sources:
                raise ValueError(f"{path}: source {value.source!r} is not in the file's sources")
        return self

    def values(self) -> list[tuple[str, Value]]:
        """Every value with its path, in the file's order. A list of values is one path with
        an index for each."""
        out: list[tuple[str, Value]] = []
        for section, part in self:
            if not isinstance(part, Strict):
                continue
            for key, value in part:
                if isinstance(value, Value):
                    out.append((f"{section}.{key}", value))
                elif isinstance(value, list):
                    items: list[Value] = value
                    out += [(f"{section}.{key}[{i}]", v) for i, v in enumerate(items)]
        return out

    def choices(self) -> list[tuple[str, Value]]:
        """The values no source gives: what a reader must know was chosen."""
        return [(path, v) for path, v in self.values() if v.choice is not None]


def read(path: Path) -> dict[str, Any]:
    """A resolved kiln's file as the data its model is made from."""
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema", None)
    return data


class Chamber(Strict):
    sides: Value
    brick_face: Value  # one brick's face on the outside of the ring
    wall: Value
    course: Value
    depth: Value
    material: Value


class Slab(Strict):
    thickness: Value
    material: Value


class Peepholes(Strict):
    count: Value
    diameter: Value
    height_in_course: Value  # the hole's centre above its course's bed


class Grooves(Strict):
    """The element grooves, evenly spaced up the wall. Their width and depth follow the coil."""

    per_course: Value  # rounds of groove in each course of brick


class Load(Strict):
    """What is fired: the ware and the shelves under it, taken at the chamber's temperature."""

    ware: Value
    shelves: Value
    material: Value  # the library material whose specific heat stands for both


class Stand(Strict):
    height: Value


class Shell(Strict):
    wall_emissivity: Value
    brick_emissivity: Value


class Elements(Strict):
    power: Value
    voltage: Value
    phase: Value
    count: Value  # elements, one to a groove
    in_series: Value  # elements in each branch across the supply
    alloy: Value
    wire_gauge: Value  # AWG
    coil_ratio: Value  # the coil's outside diameter over the wire's


class Site(Strict):
    ambient: Value


class Rating(Strict):
    cone: Value
    temperature: Value


class Printed(Strict):
    """What the maker prints of the finished kiln: checks, never inputs."""

    opening_width: Value | None = None
    volume: Value | None = None
    wall_bricks: Value | None = None
    current: Value | None = None
    breaker: Value | None = None


class RoundElectricKiln(Resolved):
    """A faceted ('round') electric top-loader: rings of whole bricks on a slab, under a lid."""

    kind: Literal["round-electric"]
    chamber: Chamber
    floor: Slab
    lid: Slab
    peepholes: Peepholes
    grooves: Grooves
    stand: Stand
    shell: Shell
    elements: Elements
    load: Load
    site: Site
    rating: Rating
    printed: Printed = Printed()


def load(path: Path) -> RoundElectricKiln:
    return RoundElectricKiln.model_validate(read(path))
