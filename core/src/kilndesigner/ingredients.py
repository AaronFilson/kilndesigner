"""Castable mix ingredients from ``ingredients.yaml``."""

from __future__ import annotations

from functools import cache
from importlib import resources
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict

WATER_DENSITY = 1000.0  # kg/m³ at room temperature


class Ingredient(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    name: str
    role: Literal["aggregate", "clay", "cement", "organic", "kyanite", "quartz", "lightweight"]
    density: str | None = None
    fired_density: str | None = None
    loi: float
    quartz: str | None = None  # free quartz in an ingredient that isn't itself quartz, e.g. a clay
    limit: str | None = None
    limit_note: str | None = None
    note: str | None = None
    source: str
    status: Literal["verified", "secondary", "excerpt"]


@cache
def ingredients() -> dict[str, Ingredient]:
    text = resources.files("kilndesigner.data").joinpath("ingredients.yaml").read_text("utf-8")
    data: list[Any] = yaml.safe_load(text)
    return {i.id: i for i in (Ingredient.model_validate(e) for e in data)}
