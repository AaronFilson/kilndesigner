"""A kiln design format in which every value carries its source (ADR 0018, proposed).

- ``values``: a value and its source (status, page, figure, printed words, spread, reason, the
  owner's answer, a borrowed fact), a band with a source for each end, a derivation, the same as
  another value, readings side by side, or "not given"; the kinds of number (angle, ratio, share).
- ``frame``: the kiln's one frame (x along the draft, y to the left, z up) and its named datums.
- ``parts``: the named parts (chambers, roofs, walls, fireboxes, openings, bag walls, flues,
  chimneys, dampers, restraints, the shell, fuels, burners and their supply, elements, oil drips,
  moving parts), each placed in the frame, related by name; ``mirror`` works out their copies.
- ``firing``: the firing as the book gives it: the draft, stages, targets, settings, fuel,
  additions, options, logs, observations.
- ``design``: the design itself, its sources and answers tables, questions and variants.
- ``relations`` and ``consistency``: the checks of its own record (no engine calls).
- ``derive``: bands, derivations and positions worked out jointly over the record.
- ``reference``: the reference mode (every value sourced) and the dataset's facts as a view.
- ``loader`` and ``writer``: YAML in, strictly; YAML out, one way.
- ``coverage.yaml``: which field carries each Phase 3 requirement (``coverage.py`` reads it).

The package is pure: it imports nothing of the engine, the surfaces or a database (an
import-linter contract checks it). ``translate`` is the one bridge: it turns a design into today's
``Kiln`` (model.py) so v1 and v2 keep running meanwhile, recording every approximation, and it is
the only module here allowed to import model.py.
"""

from kilndesigner.design2.design import Design
from kilndesigner.design2.loader import load, parse
from kilndesigner.design2.reference import facts, reference_problems, require_reference
from kilndesigner.design2.writer import write

__all__ = ["Design", "facts", "load", "parse", "reference_problems", "require_reference", "write"]
