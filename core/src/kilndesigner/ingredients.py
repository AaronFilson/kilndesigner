"""Castable mix ingredients from ``ingredients.yaml``."""

from __future__ import annotations

from functools import cache
from importlib import resources
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

WATER_DENSITY = 1000.0  # kg/m³ at room temperature

IngredientRole = Literal[
    "aggregate",
    "clay",
    "cement",
    "organic",
    "kyanite",
    "quartz",
    "lightweight",
]

MineralPhase = Literal[
    "fireclay",
    "mullite",
    "corundum",
    "quartz",
    "amorphous_silica",
    "cement_bond",
]


class Ingredient(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    name: str
    role: IngredientRole
    density: str | None = None
    fired_density: str | None = None
    crystal_density: str | None = None
    mineral_phase: MineralPhase | None = None
    mineral_shares: dict[MineralPhase, float] | None = None
    loi: float
    quartz: str | None = None  # free quartz in an ingredient that isn't itself quartz, e.g. a clay
    al2o3: float | None = None
    sio2: float | None = None
    cao: float | None = None
    fe2o3: float | None = None
    drying_shrinkage_pct: float | None = None
    firing_shrinkage_pct: float | None = None
    biogenic_silica: bool = False
    limit: str | None = None
    limit_min_share: float = 0.005
    limit_note: str | None = None
    note: str | None = None
    source: str
    status: Literal["verified", "secondary", "excerpt", "derived"]

    @model_validator(mode="after")
    def _validate_mineral_shares(self) -> Ingredient:
        if self.mineral_shares is not None:
            if not self.mineral_shares:
                raise ValueError(f"{self.id}: mineral_shares must not be empty")
            if any(v <= 0.0 for v in self.mineral_shares.values()):
                raise ValueError(f"{self.id}: mineral_shares values must be > 0")
            if abs(sum(self.mineral_shares.values()) - 1.0) > 1e-3:
                raise ValueError(
                    f"{self.id}: mineral_shares must sum to 1.0, "
                    f"got {sum(self.mineral_shares.values()):.4f}"
                )
        return self


@cache
def ingredients() -> dict[str, Ingredient]:
    text = resources.files("kilndesigner.data").joinpath("ingredients.yaml").read_text("utf-8")
    data: list[Any] = yaml.safe_load(text)
    return {i.id: i for i in (Ingredient.model_validate(e) for e in data)}
