"""Shared result types and constants for v2 statics."""

from __future__ import annotations

from dataclasses import dataclass, field

from kilndesigner.v2.statics import sources
from kilndesigner.working import Step

STATES = ("cold", "hot")
ON_STAND_IN = sources.ON_STAND_IN
G = 9.80665
"""Standard gravity, m/s² (exact by definition, 3rd CGPM, 1901)."""


@dataclass(frozen=True)
class KilnStatics:
    """Whether the kiln stands in each state (None: not modelled), the numbers that matter
    (N/m, per metre run or of circumference), what is missing, and the working."""

    kind: str
    stands: dict[str, bool | None]
    numbers: dict[str, float] = field(default_factory=dict[str, float])
    missing: str | None = None
    steps: tuple[Step, ...] = ()

    @property
    def all_stand(self) -> bool | None:
        """True when every state stands, False when one doesn't, None when not modelled."""
        if any(v is None for v in self.stands.values()):
            return None
        return all(bool(v) for v in self.stands.values())
