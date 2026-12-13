"""The heating elements: the wire, its coil and the groove that holds it.

The design states the alloy, the wire's gauge, the coil's diameter over the wire's, how many
elements there are and how they are joined. From those and the supply this works each element's
resistance, the wire's length, its surface load and the coil's pitch once it is stretched round
its groove, by Ohm's law and the wire's geometry, and holds the result to Kanthal's and the kiln
makers' published limits. The wire's own temperature is not worked: no sourced method for a coil
in a groove is held (docs/research/electrical-supply.md §4), so the alloy's limit is compared
with the chamber's temperature only, and the report says so.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from kilndesigner import library
from kilndesigner.resolved.model import RoundElectricKiln
from kilndesigner.units import Q_, si
from kilndesigner.working import Step

if TYPE_CHECKING:
    from kilndesigner.resolved.round_electric import Geometry

IN = 0.0254
# Olsen p.247: the groove is 1.25 times the coil's outside diameter wide (kiln-reference.md §18).
# His square notch (p.246) is taken as deep as it is wide.
GROOVE_OVER_COIL = 1.25
GROOVE_REFERENCE = "Olsen pp.246–247 (kiln-reference.md §18): a square notch, 1.25 × the coil"
# Kanthal, "Key data for Kanthal elements", spirals in grooves (electric-and-thermal.md §1.6)
COIL_RATIO = (5.0, 6.0)
WIRE_MM = (2.0, 5.0)
# Kanthal's general rules [S13]: the pitch is normally 2 to 4 wire diameters
PITCH_RATIO = (2.0, 4.0)
KANTHAL_REFERENCE = "Kanthal's key data and general rules (electric-and-thermal.md §1.6)"
# Krueger Pottery: about 17.5 W/in² at most for A-1 coils in brick grooves at about 2300 °F
MAX_SURFACE_LOAD = 17.5  # W/in²
SURFACE_REFERENCE = (
    "Krueger Pottery, A-1 coils in grooves at about 2300 °F (electric-and-thermal.md §1.6); "
    "Olsen gives 5–9 W/in² as normal (p.254)"
)


@dataclass(frozen=True)
class Coil:
    """The wire and its coil, and the groove they need (m)."""

    wire: float
    outside: float

    @property
    def groove(self) -> float:
        """The groove's width, and its depth: a square notch."""
        return GROOVE_OVER_COIL * self.outside


def coil(kiln: RoundElectricKiln) -> Coil:
    wire = si(library.awg_diameter(kiln.elements.wire_gauge.count()), "m")
    return Coil(wire, kiln.elements.coil_ratio.number() * wire)


@dataclass(frozen=True)
class Wire:
    """A length of resistance wire worked for a power and a voltage (SI)."""

    factor: float  # Ct at the wire's temperature
    resistance_hot: float
    resistance_cold: float
    length: float
    surface_load: float  # W/m²


def wire(
    alloy: library.Alloy, power: float, volts: float, diameter: float, temperature: float
) -> Wire:
    """The wire that gives ``power`` (W) at ``volts``, of a diameter (m), at a temperature (K).

    Kanthal's own method (its worked example, electric-and-thermal.md §1.7, which a test
    reproduces): R_T = U² / P, R_20 = R_T / Ct, L = R_20 · q / ρ_20, p = P / (π d L).
    """
    factor = alloy.temperature_factor(Q_(temperature, "K"))
    hot = volts**2 / power
    cold = hot / factor
    area_mm2 = math.pi * (diameter * 1000) ** 2 / 4
    length = cold * area_mm2 / alloy.resistivity.magnitude
    return Wire(factor, hot, cold, length, power / (math.pi * diameter * length))


@dataclass(frozen=True)
class ElementDesign:
    """One element of the set, all alike (SI)."""

    count: int
    in_series: int
    alloy: library.Alloy
    coil: Coil
    power: float  # W, each element
    volts: float  # V across each element
    amps: float  # A through each branch
    resistance_hot: float  # Ω at the kiln's rated temperature
    resistance_cold: float  # Ω at 20 °C
    wire_length: float  # m
    surface_load: float  # W/m² of the wire's surface
    rounds: int  # rounds of groove each element lies in
    groove_length: float  # m, all its rounds on the coil's centre line
    turns: float
    pitch: float  # m between turns, stretched to fill the groove
    steps: tuple[Step, ...]

    @property
    def branches(self) -> int:
        return self.count // self.in_series

    @property
    def surface_load_w_in2(self) -> float:
        return self.surface_load * IN**2

    @property
    def pitch_ratio(self) -> float:
        return self.pitch / self.coil.wire


def design(kiln: RoundElectricKiln, g: Geometry) -> ElementDesign:
    """Each element's resistance, wire and coil, with the working."""
    e = kiln.elements
    count, in_series = e.count.count(), e.in_series.count()
    if e.phase.count() != 1:
        raise ValueError("three-phase element sets aren't worked yet: only one phase")
    if count < 1 or in_series < 1 or count % in_series:
        raise ValueError(f"{count} elements can't be joined in branches of {in_series}")
    grooves = len(g.groove_levels)
    if grooves % count:
        raise ValueError(
            f"{count} elements don't fill {grooves} grooves: each element lies in a whole "
            "number of them"
        )
    rounds = grooves // count
    alloy = library.alloy(e.alloy.text())
    wound = coil(kiln)
    supply = si(e.voltage.quantity("[electric_potential]"), "V")
    power = si(e.power.quantity("[power]"), "W") / count
    volts = supply / in_series
    amps = power / volts
    rating = kiln.rating.temperature.kelvin()
    worked = wire(alloy, power, volts, wound.wire, rating)
    factor, hot, cold = worked.factor, worked.resistance_hot, worked.resistance_cold
    length, load = worked.length, worked.surface_load
    rho = alloy.resistivity.magnitude  # Ω·mm²/m
    groove_length = rounds * g.perimeter(g.inner_apothem + wound.groove / 2)
    if length <= groove_length:
        raise ValueError(
            f"the element's wire ({length:.2f} m) is shorter than its groove "
            f"({groove_length:.2f} m): it can't be coiled"
        )
    mean = wound.outside - wound.wire
    turns = math.sqrt(length**2 - groove_length**2) / (math.pi * mean)
    pitch = groove_length / turns
    steps = (
        Step(
            name="Each element's power and voltage",
            value=f"{power:.0f} W at {volts:.0f} V, {amps:.1f} A",
            formula="P = P_total / n;  V = V_supply / (elements in series);  I = P / V",
            inputs={
                "P_total": str(e.power.value),
                "V_supply": str(e.voltage.value),
                "n": str(count),
                "in series": str(in_series),
            },
        ),
        Step(
            name="Resistance",
            value=f"{hot:.2f} Ω hot, {cold:.2f} Ω at 20 °C",
            formula="R_hot = V² / P;  R_20 = R_hot / Ct",
            inputs={"Ct": f"{factor:.3f} at {rating - 273.15:.0f} °C"},
            reference=alloy.source,
            note="Ct is taken at the kiln's rated temperature; the wire runs hotter, and "
            "Ct changes by under 1 % from there to the alloy's limit.",
        ),
        Step(
            name="Wire length",
            value=f"{length:.2f} m ({length / 0.3048:.1f} ft)",
            formula="L = R_20 · (π d² / 4) / ρ_20",
            inputs={
                "d": f"{wound.wire * 1000:.3f} mm (AWG {e.wire_gauge.value})",
                "ρ_20": f"{rho:g} Ω·mm²/m",
            },
            reference="ASTM B258 wire sizes (electric-and-thermal.md §2); " + alloy.source,
        ),
        Step(
            name="Surface load",
            value=f"{load / 1e4:.2f} W/cm² ({load * IN**2:.1f} W/in²)",
            formula="p = P / (π d L)",
            reference=SURFACE_REFERENCE,
        ),
        Step(
            name="Coil",
            value=(
                f"{wound.outside * 1000:.1f} mm outside, {turns:.0f} turns, "
                f"{pitch * 1000:.2f} mm pitch ({pitch / wound.wire:.2f} × the wire)"
            ),
            formula="turns = √(L² − G²) / (π (D − d));  pitch = G / turns",
            inputs={
                "D": f"{e.coil_ratio.value} × d",
                "G": f"{groove_length:.3f} m, {rounds} round(s) of groove on the coil's centre",
            },
            reference=KANTHAL_REFERENCE,
            note="The tails through the terminal brick and the crossing between rounds are "
            "left out of G.",
        ),
        Step(
            name="Groove",
            value=f"{wound.groove * 1000:.1f} mm wide and deep",
            formula="1.25 × D",
            reference=GROOVE_REFERENCE,
        ),
    )
    return ElementDesign(
        count,
        in_series,
        alloy,
        wound,
        power,
        volts,
        amps,
        hot,
        cold,
        length,
        load,
        rounds,
        groove_length,
        turns,
        pitch,
        steps,
    )
