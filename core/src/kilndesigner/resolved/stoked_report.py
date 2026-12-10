"""What the reports of kilns fired by hand on their own draft share (``stoked``): the fire at
the rating by air ratio, the gas's path, a firing in a line, and each brick against the heat
it faces."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from kilndesigner import library
from kilndesigner.resolved.firing import SteadyLoss
from kilndesigner.resolved.report import LB, Check, fahrenheit, firing_dict
from kilndesigner.resolved.stoked import CHIMNEY, SettledPath, StokedFiring
from kilndesigner.units import si

# The air ratios the fire at the rating is shown at: hard reduction, reducing, neutral, clear
AIR_RATIOS = (0.8, 0.9, 1.0, 1.2)
IN_WC = 249.0889  # Pa
FT = 0.3048
# Olsen p.79, Principle 4: the rate of draft "ideally should be 4 to 5ft (122 to 152cm) per
# second for natural draft kilns... the rate of draft when the kiln is operating at greatest
# efficiency, usually after 2000°F (1093°C) in cone 10 kilns". It is timed by smoke from the
# firebox to the chimney's top, over the path's length (Fig. 3-13: 45 ft in about 10 s)
DRAFT_RATE = (4.0, 5.0)  # ft/s
DRAFT_RATE_FROM = 2000.0  # °F
# A cord of air-dried wood, by species: 2,000 to 4,200 lb (wood-fuel.md §1, USU Table 1)
CORD_LB = (2000.0, 4200.0)


def fired(air_ratio: float) -> str:
    """What potters call a fire at an air ratio."""
    if air_ratio < 0.85:
        return "hard reduction"
    if air_ratio < 0.99:
        return "reducing"
    return "neutral" if air_ratio < 1.05 else "clear"


def fire_lines(
    path: SettledPath, airs: Sequence[SettledPath], loss: SteadyLoss, water: float
) -> list[str]:
    """The fire at the rating, a row to each air ratio. ``water``: lb of wood as stoked to
    the lb oven-dry."""
    rows = [
        f"| {a.air_ratio:g}, {fired(a.air_ratio)} | {a.air * 3600:.0f} kg/h | "
        f"{a.fuel * 3600 * water / LB:.0f} lb/h | {a.heat / 1000:.0f} kW | "
        f"{fahrenheit(a.gas_temperature):.0f} °F | {a.kept / 1000:.0f} kW | "
        f"{(a.kept - loss.total) / 1000:+.0f} kW |"
        for a in airs
    ]
    best = max(airs, key=lambda a: a.kept)
    return [
        f"## The fire at {fahrenheit(path.chamber):.0f} °F",
        "",
        "The chimney sets the most air the kiln can have; the stoker sets the wood, and so "
        "the air ratio. Each row is the kiln held at its rated temperature with the chimney "
        "warmed through and nothing held back, the wood stoked to keep that air ratio. "
        "Wood is as stoked, with its water. The last column is what the fire leaves in the "
        f"kiln over the {loss.total / 1000:.0f} kW the shell loses: what is left to heat "
        "ware and brick.",
        "",
        "| Air ratio | Air drawn | Wood | Fire | Gas over the ware | Kept | Over the loss |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
        f"- The kiln does best near a neutral fire: {best.kept / 1000:.0f} kW kept at an "
        f"air ratio of {best.air_ratio:g}. Reducing, the air is short and unburnt gas "
        "leaves with its heat; with spare air, the spare leaves hot.",
        f"- The design reduces at {path.air_ratio:g} here: it burns "
        f"{path.fuel * 3600 * water / LB:.0f} lb of wood an hour and keeps "
        f"{path.kept / path.heat:.0%} of its heat.",
        "- The air ratio is how the kiln is fired, not a limit of the kiln: a stoker who "
        "lets the fire run lean loses heat to the spare air, and closes the inlets or "
        "stokes harder.",
        "",
    ]


def path_lines(p: SettledPath, time: str) -> list[str]:
    """The gas's path at the rating: a row to each leg, then the lift, the gas, its time in
    the chamber (``time``: what to call it), the flame and the heat it gives."""
    in2 = 0.0254**2
    rows = [
        f"| {leg.name} | "
        + (f"{leg.area / in2:.0f} in² | {leg.velocity:.2f} m/s" if leg.area else "| ")
        + f" | {leg.buoyancy:+.1f} | {leg.loss:.2f} |"
        for leg in p.legs
    ]
    return [
        f"## The gas's path at {fahrenheit(p.chamber):.0f} °F",
        "",
        f"Fired at an air ratio of {p.air_ratio:g}, the chimney draws {p.air * 3600:.0f} kg "
        f"of air an hour, which burns {p.fuel * 3600:.1f} kg of oven-dry wood and makes "
        f"{p.gas * 3600:.0f} kg of products. Lift and loss are in pascals (249 Pa is "
        "1 in w.c.).",
        "",
        "| Piece of the path | Flow area | Velocity | Lift | Loss |",
        "|---|---|---|---|---|",
        *rows,
        "",
        f"- **The lift**, {p.lift:.1f} Pa ({p.lift / IN_WC:.3f} in w.c.), is all taken up "
        "by the path's losses at this flow: that is what sets the flow.",
        f"- **The gas** is {fahrenheit(p.gas_temperature):.0f} °F in the chamber, "
        f"{(p.gas_temperature - p.chamber) * 1.8:.0f} °F above the ware it heats. It "
        f"enters the chimney at that, averages {fahrenheit(p.stack):.0f} °F on the way up "
        f"and leaves the top at {fahrenheit(p.top):.0f} °F.",
        f"- **{time}:** {p.residence:.1f} s, the chamber taken empty.",
        f"- **Flame:** {fahrenheit(p.flame_temperature):.0f} °F at its hottest (adiabatic).",
        f"- **Heat to the ware and brick:** the gas moves at {p.clearance_velocity:.2f} m/s "
        f"past the setting and gives {p.convection:.1f} W/(m²·K) by convection; its own "
        f"radiation (emissivity {p.gas_emissivity:.2f}) gives {p.radiation:.0f}.",
    ]


def draft_rate(path: SettledPath, along: float, up: float) -> float:
    """The rate of draft as the book times it (m/s): the gas's path, ``along`` m through the
    kiln to the chimney's foot and ``up`` m to its top, over the gas's time in the chamber
    (taken empty) and up the flue."""
    return (along + up) / (path.residence + up / path.leg(CHIMNEY).velocity)


def draft_rate_check(path: SettledPath, along: float, up: float, way: str) -> Check:
    """The kiln's rate of draft at its rated temperature, nothing held back, against the
    book's 4 to 5 ft a second. ``way``: the path whose length is taken, in words."""
    rate = draft_rate(path, along, up) / FT
    low, high = DRAFT_RATE
    return Check(
        "Rate of draft",
        f"{low:g} to {high:g} ft a second, past {DRAFT_RATE_FROM:.0f} °F",
        f"{rate:.1f} ft a second over {(along + up) / FT:.0f} ft of path, nothing held back",
        "agrees" if low <= rate <= high else "differs",
        'Olsen p.79, Principle 4: the rate "when the kiln is operating at greatest '
        "efficiency\", timed by smoke from the firebox to the chimney's top. The model's is "
        f"the gas's path ({way}) over its time in the chamber, taken empty, and up the flue, "
        f"at {fahrenheit(path.chamber):.0f} °F with nothing held back: the most this path can "
        "draw, with no bed, ware or damper in its way. A kiln fired at the book's rate takes "
        f"about {(low + high) / 2 / rate:.0%} of that air.",
    )


def fired_text(firing: StokedFiring, water: float, load: str = "ware") -> str:
    """One firing in a line: how it was fired, how long it took, and the wood it burned.
    ``load``: what the load's weight is of."""
    what = f"with {firing.load_mass / LB:.0f} lb of {load}" if firing.load_mass else "empty"
    if firing.followed:
        how = "Along the logged firing wherever it can keep to it, the air held to the fire's need"
    elif firing.pace is None:
        how = "Flat out"
    else:
        how = f"Held to {firing.pace * 3600:.0f} °C an hour where it can do better" + (
            ", by the wood alone with everything open until the fire reduces"
            if firing.opened
            else ", the air held to the fire's need"
        )
    if not firing.reached:
        return (
            f"- {how}, {what}: does not reach {fahrenheit(firing.target):.0f} °F in "
            f"{firing.points[-1].time / 3600:.0f} h."
        )
    burned = firing.fuel_burned * water / LB
    return (
        f"- {how}, {what}: {fahrenheit(firing.target):.0f} °F in "
        f"{(firing.time_to_target or 0) / 3600:.1f} h, the last 100 °C at "
        f"{firing.final_rate:.0f} °C an hour, on {burned:,.0f} lb of wood as stoked "
        f"({burned / CORD_LB[1]:.2f} to {burned / CORD_LB[0]:.2f} of a cord by the wood's "
        f"weight to the cord, wood-fuel.md §1); the fire at its hardest "
        f"{firing.power / 1000:.0f} kW."
    )


def stoked_dict(firing: StokedFiring) -> dict[str, Any]:
    return {
        **firing_dict(firing),
        "pace_K_per_h": None if firing.pace is None else firing.pace * 3600,
        "dry_fuel_kg": firing.fuel_burned,
        "first_lift_Pa": firing.stokes[0].lift,
        "last_lift_Pa": firing.stokes[-1].lift,
        "largest_air_share": max(s.share for s in firing.stokes),
    }


def path_dict(path: SettledPath, legs: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {
        "chamber_K": path.chamber,
        "gas_K": path.gas_temperature,
        "chimney_mean_K": path.stack,
        "chimney_top_K": path.top,
        "air_ratio": path.air_ratio,
        "fuel_kg_per_s": path.fuel,
        "air_kg_per_s": path.air,
        "heat_W": path.heat,
        "kept_W": path.kept,
        "lift_Pa": path.lift,
        "residence_s": path.residence,
        "flame_K": path.flame_temperature,
        "clearance_velocity_m_per_s": path.clearance_velocity,
        "convection_W_per_m2K": path.convection,
        "gas_emissivity": path.gas_emissivity,
        "gas_radiation_W_per_m2K": path.radiation,
    }
    if legs:
        out["legs"] = [asdict(leg) for leg in path.legs]
    return out


def brick_limit(part: str, material_id: str, rating: float) -> Check:
    """A brick at a hot face against the chamber's temperature (K)."""
    limit = library.material(material_id).max_service_temperature
    if limit is None:
        return Check(
            f"Brick limit, {part}",
            f"at {fahrenheit(rating):.0f} °F",
            f"{material_id}: no rated limit",
            "note",
            "No maker or standard rates this material for kiln heat.",
        )
    limit_k = si(limit, "K")
    return Check(
        f"Brick limit, {part}",
        f"at {fahrenheit(rating):.0f} °F",
        f"{material_id} to {fahrenheit(limit_k):.0f} °F",
        "agrees" if limit_k >= rating - 1e-6 else "differs",
        "The hot face is at the chamber's temperature.",
    )
