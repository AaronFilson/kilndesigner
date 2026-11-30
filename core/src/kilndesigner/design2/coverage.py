"""The requirements coverage note (coverage.yaml): which field carries each Phase 3 requirement."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field

from kilndesigner.design2.loader import read_yaml
from kilndesigner.design2.values import Spec

COVERAGE = Path(__file__).with_name("coverage.yaml")


class Covered(Spec):
    id: str = Field(pattern=r"^R-[a-z0-9-]+$")
    carried: Literal["yes", "partly", "no"]
    fields: list[str] = Field(default_factory=list[str])
    functions: list[str] = Field(default_factory=list[str])
    prototypes: list[str] = Field(default_factory=list[str])
    note: str | None = None


def coverage() -> list[Covered]:
    data = read_yaml(COVERAGE.read_text(encoding="utf-8"))
    return [Covered.model_validate(item) for item in data["requirements"]]
