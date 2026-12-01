"""Design-file adapter for the v2 draft solver (`draft.py` + `paths.py`)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from kilndesigner.model import Kiln
from kilndesigner.v2.heat import paths
from kilndesigner.v2.heat.draft import ROUGH, Intakes, Path


def kiln_path(
    kiln: Kiln,
    *,
    grate_bar: float | None = None,
    rough: float = ROUGH,
    intake: Intakes | None = None,
    inputs: Any = None,
    segments: int = 1,
) -> Path:
    """The gas path of a design as built, from its air intakes to its chimney's top (C1:
    `paths.py`, which holds the forms). ``grate_bar``: the grate's bar thickness (m), which the
    design file doesn't carry (the fast-fire's ¾ in rod is printed, Olsen p.204); without it the
    grate's loss is left out and said so. ``intake``: the fireboxes' air intakes (ADR 0017
    decision 9; the design file holds none: the dataset's areas); without them, the design's
    openings. ``inputs``: what else the design file can't say (`paths.Inputs`), the dataset's;
    the two above fill its fields where it leaves them out. ``segments``: a single chamber cut
    into that many zones along its length, as the heat model cuts it. Refused, naming the input,
    where nothing bounds a piece of the path."""
    given = inputs if isinstance(inputs, paths.Inputs) else paths.Inputs()
    if given.grate_bar is None and grate_bar is not None:
        given = replace(given, grate_bar=grate_bar)
    if given.intake is None and intake is not None:
        given = replace(given, intake=intake)
    return paths.kiln_path(kiln, given, rough=rough, segments=segments)
