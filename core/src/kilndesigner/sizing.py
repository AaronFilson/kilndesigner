"""Gas burner catalog lookup helpers (leaf data module)."""

from __future__ import annotations

from functools import cache
from importlib import resources
from typing import Any, Literal

import yaml


@cache
def gas_data() -> dict[str, Any]:
    text = resources.files("kilndesigner.data").joinpath("gas.yaml").read_text(encoding="utf-8")
    data: dict[str, Any] = yaml.safe_load(text)
    return data


def named_model(kind: Literal["venturi", "power"], named: str) -> str | None:
    """The library's name for the burner a design names: 'MR100' or 'Ward MB400' will do."""
    for name in gas_data()[f"{kind}_burners"]["models"]:
        if (name if kind == "venturi" else f"Ward {name}").endswith(named):
            return str(name)
    return None


__all__ = [
    "gas_data",
    "named_model",
]
