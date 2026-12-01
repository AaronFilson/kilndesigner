"""A round kiln's spherical dome on its round wall, cut and solved via ``dome.py``."""

from __future__ import annotations

import math
from dataclasses import dataclass

from kilndesigner.model import Dome as DomeRoof
from kilndesigner.model import Kiln
from kilndesigner.units import Q_, si
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.statics import sources
from kilndesigner.v2.statics.dome import (
    GROUND,
    DomeShell,
    problem,
    section,
    stand_ins,
)
from kilndesigner.v2.statics.rigid import Status, assemble, force_on, solve
from kilndesigner.working import Step, show


def kiln_not_modelled(kiln: Kiln) -> str | None:
    """Why a kiln's dome isn't built as a dome of revolution, or None."""
    roof = kiln.roof
    if not isinstance(roof, DomeRoof):
        return f"not a dome: {roof.type}"
    if kiln.chamber.shape != "round":
        return (
            "a dome over a square or curved plan (a sail dome) isn't a dome of revolution: its "
            "thrust network, which force pattern carries it to the corners, isn't built"
        )
    if len({layer.material for layer in kiln.lining.walls}) > 1:
        return "a round wall of several materials isn't built"
    return None


@dataclass(frozen=True)
class DomeResult:
    """A round kiln's dome on its wall, in one state: whether it stands with hoop compression and
    as lunes, the least push at its springing per metre of circumference (on fixed ground), whether
    a hot verdict rests on the crushing stand-ins alone, and the working."""

    state: str
    stands: bool
    stands_as_lunes: bool
    thrust: float  # N/m of the springing's circumference
    steps: tuple[Step, ...]
    on_stand_in: bool = False


def kiln_dome(kiln: Kiln, state: str = "cold", rings: int = 40) -> DomeResult:
    """A round kiln's spherical dome on its round wall, both from the design file: the acting
    ring's layers the shell, the layers over it its load, the wall's courses 2½ in."""
    why = kiln_not_modelled(kiln)
    if why is not None:
        raise NotModelledError(why)
    roof = kiln.roof
    assert isinstance(roof, DomeRoof)
    layers = kiln.lining.for_face("roof")
    acting, over = layers[: roof.acting_ring], layers[roof.acting_ring :]
    t = sum(si(x.thickness, "m") for x in acting)
    rho = sources.density(acting[0].material)
    span, rise = si(kiln.chamber.width, "m"), si(roof.rise, "m")
    shell = DomeShell.from_span_rise(span, rise, t, rho, rings)
    loads = [(si(x.thickness, "m"), sources.density(x.material)) for x in over]
    wall_t = sum(si(x.thickness, "m") for x in kiln.lining.walls)
    wall_rho = sources.density(kiln.lining.walls[0].material)
    height = si(kiln.chamber.height, "m")
    courses = max(1, round(height / sources.COURSE.value))
    mu = sources.MU_COLD if state == "cold" else sources.MU_HOT
    materials = (acting[0].material, kiln.lining.walls[0].material)
    crush = stand_ins(*materials) if state == "hot" else None
    sec = section(shell, True, (wall_t, height, wall_rho, courses), overburden=loads)
    ok = solve(problem(sec, mu.value, crush)).status is Status.OPTIMAL
    on_stand_in = (not ok and crush is not None
                   and solve(problem(sec, mu.value)).status is Status.OPTIMAL)  # fmt: skip
    lunes = section(shell, False, (wall_t, height, wall_rho, courses), overburden=loads)
    ok_lunes = solve(problem(lunes, mu.value)).status is Status.OPTIMAL  # crown: a point, no block
    ground = section(shell, True, overburden=loads)
    p = problem(ground, mu.value, crush)
    least = solve(p, force_on(assemble(p), ground, GROUND, 0), 1)
    r_s = shell.radius * math.sin(shell.springing)
    thrust = least.value / r_s if least.status is Status.OPTIMAL else math.nan
    hot_note = mu.note
    if crush is not None:
        hot_note = f"{mu.note}; the hot crushing stand-ins at the masonry's joints: " + ", ".join(
            f"{t} {v / sources.PSI:.0f} psi" for t, v in crush.items()
        )
        hot_note += f"; no verdict: {sources.ON_STAND_IN}" if on_stand_in else ""
    steps = (
        Step(
            name="The dome as rings of revolution",
            value=f"inner radius {show(Q_(shell.radius, 'm'), 'inch')}, springing "
            f"{math.degrees(shell.springing):.1f}° from the crown, {rings} rings; on a "
            f"{show(Q_(wall_t, 'm'), 'inch')} round wall {show(Q_(height, 'm'), 'inch')} high",
            formula="R = (D²/4 + h²)/(2h); per radian of azimuth, conical joints, hoop "
            "compression pushing each ring out, no hoop tension",
            reference="Heyman's hemisphere 0.042, Nodargi & Bisegna 0.04284 (domes-over-doors.md "
            "§D1): reproduced, 0.0428",
        ),
        Step(
            name=f"Friction ({state})",
            value=f"μ = {mu.value}",
            reference=mu.reference,
            note=hot_note,
        ),
        Step(
            name="An admissible state on the wall",
            value=("found" if ok else "none")
            + "; as lunes (no hoop force): "
            + ("found" if ok_lunes else "none"),
            reference="the LP of rigid.py (statics-software.md §11)",
        ),
        Step(
            name="The least push at the springing, a metre of its circumference",
            value=f"{thrust:.4g} N/m ({si(Q_(thrust, 'N/m'), 'lbf/ft'):.4g} lbf/ft)",
            formula="h = H/r_s, H the least horizontal push per radian on fixed supports "
            "(Lau 2006 Eq. 3.1)",
        ),
    )
    return DomeResult(state, ok, ok_lunes, thrust, steps, on_stand_in)
