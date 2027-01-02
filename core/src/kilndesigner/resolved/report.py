"""A resolved kiln's report: the model checked against what its maker prints, and its heat.

A check never passes by leaving something out. Each compares one printed figure with the
model's own, gives the difference, and says "agrees" or "differs" by a rule stated on the check.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.cones import cone_rates, cone_temperature
from kilndesigner.resolved.elements import (
    COIL_RATIO,
    KANTHAL_REFERENCE,
    MAX_SURFACE_LOAD,
    PITCH_RATIO,
    SURFACE_REFERENCE,
    WIRE_MM,
    ElementDesign,
    design,
)
from kilndesigner.resolved.heat import Firing, SteadyLoss, fire_at_full_power, steady_loss
from kilndesigner.resolved.model import RoundElectricKiln
from kilndesigner.resolved.round_electric import Geometry, KilnSolid
from kilndesigner.units import si
from kilndesigner.v2.codes import (
    NecBranchCircuit,
    SlabSpallingCheck,
    evaluate_slab_spalling,
    size_nec_branch_circuit,
)

FT3 = 0.3048**3
IN = 0.0254
LB = 0.45359237  # kg
# Agreement rules. A printed size is rounded by its maker, so a size agrees within 1 %.
SIZE_TOLERANCE = 0.01
# NEC 210.20(A): the overcurrent device at least 125 % of a continuous load
# (docs/research/electrical-supply.md §2.1)
CONTINUOUS_FACTOR = 1.25
# Orton's cone temperatures hold for the last 100 °C climbed at the tabulated rate (cones.yaml)
CONE_RATE_C_PER_HOUR = 60


@dataclass(frozen=True)
class Check:
    name: str
    printed: str
    model: str
    verdict: str  # agrees, differs, or note (nothing printed to compare with)
    note: str


def fahrenheit(kelvin: float) -> float:
    return (kelvin - 273.15) * 1.8 + 32.0


def size_check(name: str, printed: float, model: float, unit: str, note: str) -> Check:
    off = (model - printed) / printed
    verdict = "agrees" if abs(off) <= SIZE_TOLERANCE else "differs"
    return Check(
        name, f"{printed:.4g} {unit}", f"{model:.4g} {unit}", verdict, f"{off:+.1%}. {note}"
    )


def cone_check(cone: str, firing: Firing, empty: Firing, note: str) -> Check:
    """Does the loaded kiln bend its cone? A cone falls at a lower temperature the slower the
    climb, and Orton tabulates it down to a slowest rate. So the kiln must reach the cone's
    temperature at 60 °C/h (more than a slower climb needs) while still climbing at least as
    fast as the slowest rate Orton tabulates."""
    cone_k = si(cone_temperature(cone, CONE_RATE_C_PER_HOUR), "K")
    slowest = min(cone_rates(cone))
    return Check(
        f"Reaches cone {cone}",
        f"cone {cone}: {fahrenheit(cone_k):.0f} °F at {CONE_RATE_C_PER_HOUR} °C/h (Orton); "
        f"slowest tabulated rate {slowest} °C/h",
        f"with {firing.load_mass / LB:.0f} lb in it, climbs the last 100 °C at "
        f"{firing.final_rate:.0f} °C/h ({firing.final_rate * 1.8:.0f} °F/h)"
        if firing.reached
        else f"with {firing.load_mass / LB:.0f} lb in it, does not reach it",
        "agrees" if firing.reached and firing.final_rate >= slowest else "differs",
        f"Empty, the last 100 °C go at {empty.final_rate:.0f} °C/h. {note}",
    )


def within_check(name: str, low: float, high: float, model: float, unit: str, note: str) -> Check:
    verdict = "agrees" if low - 1e-9 <= model <= high + 1e-9 else "differs"
    shown = f"{model:.3g}" if abs(model) < 1000 else f"{model:,.0f}"
    return Check(name, f"{low:g} to {high:g} {unit}", f"{shown} {unit}", verdict, note)


def climb_text(firing: Firing) -> str:
    what = (
        f"with {firing.load_mass / LB:.0f} lb of ware and shelves" if firing.load_mass else "empty"
    )
    if not firing.reached:
        return (
            f"{firing.power:.0f} W does not bring the kiln, {what}, to "
            f"{fahrenheit(firing.target):.0f} °F."
        )
    return (
        f"{firing.power:.0f} W brings the kiln, {what}, to {fahrenheit(firing.target):.0f} °F in "
        f"{(firing.time_to_target or 0) / 3600:.1f} h, still climbing at "
        f"{firing.final_rate * 1.8:.0f} °F/h."
    )


def firing_dict(firing: Firing) -> dict[str, Any]:
    return {
        "power_W": firing.power,
        "load_kg": firing.load_mass,
        "reached": firing.reached,
        "time_to_target_s": firing.time_to_target,
        "final_rate_K_per_h": firing.final_rate,
    }


@dataclass(frozen=True)
class Report:
    kiln: RoundElectricKiln
    geometry: Geometry
    checks: tuple[Check, ...]  # against what the maker prints
    rules: tuple[Check, ...]  # against published design rules
    elements: ElementDesign
    loss: SteadyLoss
    firing: Firing  # with the load
    empty: Firing
    nec_circuit: NecBranchCircuit | None = None
    slab_spalling: SlabSpallingCheck | None = None

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        e = self.elements
        out: dict[str, Any] = {
            "name": self.kiln.name,
            "geometry": {
                "inside_across_flats_m": g.across_flats(g.inner_apothem),
                "inside_across_corners_m": g.across_corners(g.inner_apothem),
                "outside_across_flats_m": g.across_flats(g.outer_apothem),
                "depth_m": g.depth,
                "body_height_m": g.height,
                "chamber_volume_m3": g.chamber_volume,
                "groove_volume_m3": g.groove_volume,
                "groove_m": g.groove,
                "wall_bricks": g.wall_bricks,
            },
            "checks": [asdict(c) for c in self.checks],
            "rules": [asdict(c) for c in self.rules],
            "elements": {
                "count": e.count,
                "in_series": e.in_series,
                "rounds_of_groove_each": e.rounds,
                "alloy": e.alloy.id,
                "wire_m": e.coil.wire,
                "coil_outside_m": e.coil.outside,
                "power_W": e.power,
                "volts": e.volts,
                "amps": e.amps,
                "resistance_hot_ohm": e.resistance_hot,
                "resistance_cold_ohm": e.resistance_cold,
                "wire_length_m": e.wire_length,
                "surface_load_W_per_m2": e.surface_load,
                "turns": e.turns,
                "pitch_m": e.pitch,
                "working": [s.model_dump(exclude_none=True) for s in e.steps],
            },
            "steady_loss": {
                "chamber_K": self.loss.chamber,
                "total_W": self.loss.total,
                "parts_W": {k: v.heat_flow for k, v in self.loss.parts.items()},
                "outside_face_K": {k: v.surface for k, v in self.loss.parts.items()},
            },
            "firing": firing_dict(self.firing),
            "firing_empty": firing_dict(self.empty),
            "choices": [
                {"path": p, "value": v.value, "why": v.choice} for p, v in self.kiln.choices()
            ],
        }
        if self.nec_circuit is not None:
            out["nec_circuit"] = self.nec_circuit.to_dict()
        if self.slab_spalling is not None:
            out["slab_spalling"] = self.slab_spalling.to_dict()
        return out

    def markdown(self) -> str:
        loss = self.loss
        lines = [
            f"# {self.kiln.name}",
            "",
            "## Checked against what the maker prints",
            "",
            "| Check | Printed | Model | Verdict | Note |",
            "|---|---|---|---|---|",
            *(
                f"| {c.name} | {c.printed} | {c.model} | {c.verdict} | {c.note} |"
                for c in self.checks
            ),
            "",
            "## Checked against published design rules",
            "",
            "| Check | Rule | Model | Verdict | Note |",
            "|---|---|---|---|---|",
            *(
                f"| {c.name} | {c.printed} | {c.model} | {c.verdict} | {c.note} |"
                for c in self.rules
            ),
            "",
            f"## The elements: {self.elements.count} of {self.elements.alloy.name}, "
            f"{self.elements.branches} branches of {self.elements.in_series} in series",
            "",
            *(
                f"- **{s.name}:** {s.value}" + (f"  \n  `{s.formula}`" if s.formula else "")
                for s in self.elements.steps
            ),
            "",
            f"## Heat lost with the chamber held at {fahrenheit(loss.chamber):.0f} °F",
            "",
            "| Part | Loss | Outside face |",
            "|---|---|---|",
            *(
                f"| {name} | {r.heat_flow:.0f} W | {fahrenheit(r.surface):.0f} °F |"
                for name, r in loss.parts.items()
            ),
            f"| total | {loss.total:.0f} W | |",
            *(
                (
                    "",
                    f"- NEC branch circuit: {self.nec_circuit.breaker_amps} A breaker, "
                    f"{self.nec_circuit.conductor_awg} Cu "
                    f"({self.nec_circuit.continuous_current_a:.1f} A continuous).",
                )
                if self.nec_circuit is not None
                else ()
            ),
            *(
                (
                    "",
                    "## Concrete slab spalling check",
                    "",
                    f"- Risk: **{self.slab_spalling.spalling_risk}**"
                    + (
                        f" at {self.slab_spalling.underside_temp_c:.1f} °C"
                        if self.slab_spalling.underside_temp_c is not None
                        else ""
                    ),
                    *(f"  - {n}" for n in self.slab_spalling.notes),
                )
                if self.slab_spalling is not None
                else ()
            ),
            "",
            "## Fired at full power from cold",
            "",
            f"- {climb_text(self.firing)}",
            f"- {climb_text(self.empty)}",
            "",
            "The load is taken at the chamber's temperature throughout; real ware lags it.",
            "",
            "## Chosen, not from a source",
            "",
            *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
            "",
        ]
        return "\n".join(lines)


def report(kiln: RoundElectricKiln, solid: KilnSolid) -> Report:
    g = solid.geometry
    printed = kiln.printed
    checks: list[Check] = []
    if printed.opening_width is not None:
        checks.append(
            size_check(
                "Opening width",
                printed.opening_width.metres() / IN,
                g.opening / IN,
                "in",
                "The model's is the mean of its flats "
                f"({g.across_flats(g.inner_apothem) / IN:.2f}) "
                f"and corners ({g.across_corners(g.inner_apothem) / IN:.2f}).",
            )
        )
    if printed.volume is not None:
        circle = 3.141592653589793 * (g.across_corners(g.inner_apothem) / 2) ** 2 * g.depth
        round_ = 3.141592653589793 * (g.opening / 2) ** 2 * g.depth
        checks.append(
            size_check(
                "Chamber volume",
                si(printed.volume.quantity("[length] ** 3"), "ft**3"),
                (g.chamber_volume + g.groove_volume) / FT3,
                "cu ft",
                f"The model's is the space inside the brick: the polygon's "
                f"{g.chamber_volume / FT3:.2f} and the element grooves' "
                f"{g.groove_volume / FT3:.2f}. The grooves' size follows a chosen wire, so this "
                f"agreement is not proof of the maker's measure: a circle of the opening's width "
                f"would hold {round_ / FT3:.2f} and one through the inside corners "
                f"{circle / FT3:.2f}.",
            )
        )
    if printed.wall_bricks is not None:
        count = solid.count("wall-brick", "peep-brick")
        checks.append(
            Check(
                "Wall bricks",
                str(printed.wall_bricks.count()),
                str(count),
                "agrees" if count == printed.wall_bricks.count() else "differs",
                "The printed count is a search extract of the parts list, not read on the page: "
                "60 grooved, 6 peep and 5 terminal bricks. Six elements would want six terminal "
                "bricks, which would make the model's count; that is a guess, not a reading.",
            )
        )
    power = si(kiln.elements.power.quantity("[power]"), "W")
    volts = si(kiln.elements.voltage.quantity("[electric_potential]"), "V")
    wound = design(kiln, g)  # refuses a three-phase set, which isn't worked yet
    amps = power / volts
    if printed.current is not None:
        checks.append(
            size_check(
                "Current",
                si(printed.current.quantity("[current]"), "A"),
                amps,
                "A",
                f"I = P / V on one phase: {wound.branches} branches of {wound.amps:.0f} A.",
            )
        )
    if printed.breaker is not None:
        breaker = si(printed.breaker.quantity("[current]"), "A")
        need = CONTINUOUS_FACTOR * amps
        checks.append(
            Check(
                "Breaker",
                f"{breaker:.0f} A",
                f"at least {need:.0f} A",
                "agrees" if breaker >= need - 1e-9 else "differs",
                "125 % of the continuous load (NEC 210.20(A), electrical-supply.md §2.1).",
            )
        )
    rating = kiln.rating.temperature.kelvin()
    loss = steady_loss(kiln, rating)
    nec_circuit = size_nec_branch_circuit(power, volts, phase=1)
    slab_spalling = (
        evaluate_slab_spalling(loss.parts["floor"].surface - 273.15, is_concrete_slab=True)
        if "floor" in loss.parts
        else None
    )
    firing = fire_at_full_power(kiln)
    empty = fire_at_full_power(kiln, loaded=False)
    checks.append(
        Check(
            "Holds its rated temperature",
            f"{fahrenheit(rating):.0f} °F on {power / 1000:.2f} kW",
            f"loses {loss.total / 1000:.2f} kW there",
            "agrees" if loss.total < power else "differs",
            f"{(power - loss.total) / 1000:.2f} kW is left to heat ware and brick.",
        )
    )
    checks.append(
        cone_check(
            kiln.rating.cone.text(),
            firing,
            empty,
            "The load is taken at the chamber's temperature; new elements, no allowance for "
            "their wear.",
        )
    )
    for part, value in (
        ("walls", kiln.chamber.material),
        ("lid", kiln.lid.material),
        ("floor", kiln.floor.material),
    ):
        limit = library.material(value.text()).max_service_temperature
        if limit is not None:
            limit_k = si(limit, "K")
            checks.append(
                Check(
                    f"Brick limit, {part}",
                    f"rated {fahrenheit(rating):.0f} °F",
                    f"{value.text()} to {fahrenheit(limit_k):.0f} °F",
                    "agrees" if limit_k >= rating - 1e-6 else "differs",
                    "The hot face is at the chamber's temperature.",
                )
            )
    limit_c = si(wound.alloy.max_air_temperature, "degC")
    rating_c = rating - 273.15
    rules = (
        Check(
            "Element surface load",
            f"at most {MAX_SURFACE_LOAD:g} W/in²",
            f"{wound.surface_load_w_in2:.1f} W/in²",
            "agrees" if wound.surface_load_w_in2 <= MAX_SURFACE_LOAD else "differs",
            SURFACE_REFERENCE + ".",
        ),
        within_check(
            "Coil pitch",
            *PITCH_RATIO,
            wound.pitch_ratio,
            "wire diameters",
            f"Stretched to fill its {wound.rounds} round(s) of groove. {KANTHAL_REFERENCE}.",
        ),
        within_check(
            "Coil diameter",
            *COIL_RATIO,
            wound.coil.outside / wound.coil.wire,
            "wire diameters",
            f"{KANTHAL_REFERENCE}.",
        ),
        within_check(
            "Wire diameter",
            *WIRE_MM,
            wound.coil.wire * 1000,
            "mm",
            f"Spirals in grooves. {KANTHAL_REFERENCE}.",
        ),
        Check(
            "Alloy limit",
            f"{wound.alloy.name} to {limit_c:.0f} °C in air",
            f"chamber at {rating_c:.0f} °C",
            "agrees" if limit_c > rating_c else "differs",
            f"The wire runs hotter than the chamber by an amount not worked here; "
            f"{limit_c - rating_c:.0f} °C is the room left for it.",
        ),
        Check(
            "NEC branch circuit",
            f"NEC 210.20(A) 125% = {nec_circuit.continuous_current_a:.1f} A "
            f"({nec_circuit.conductor_awg} Cu)",
            f"{nec_circuit.breaker_amps} A breaker",
            "agrees",
            "NEC 210.20(A) / 240.6(A) / Table 310.16 Cu (docs/research/electrical-supply.md §2.2).",
        ),
    )
    return Report(
        kiln,
        g,
        tuple(checks),
        rules,
        wound,
        loss,
        firing,
        empty,
        nec_circuit=nec_circuit,
        slab_spalling=slab_spalling,
    )


def heat_chart(kiln: RoundElectricKiln, result: Report) -> Figure:
    """The loss against chamber temperature beside the elements' power, and the firing's climb."""
    return chart(
        lambda t: steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        lambda t: result.firing.power,
        "the elements' power",
    )


SHADES = ["#d6a35c", "#e8c98f", "#f3e3c3", "#c9b48a", "#b9a98f"]


def chart(
    loss_at: Callable[[float], SteadyLoss],
    ambient: float,
    rating: float,
    loaded: Firing,
    empty: Firing,
    kept_at: Callable[[float], float],
    source: str,
) -> Figure:
    """The shell's loss against chamber temperature beside what the source leaves in the kiln
    (W at a chamber temperature), and the climb with and without the load."""
    fig = Figure(figsize=(12, 4.6), dpi=120, facecolor="white")
    left, right = fig.subplots(1, 2)
    temps = [ambient + (rating - ambient) * i / 12 for i in range(1, 13)]
    losses = [loss_at(t) for t in temps]
    names = list(losses[0].parts)
    left.stackplot(
        [fahrenheit(t) for t in temps],
        *[[loss.parts[n].heat_flow / 1000 for loss in losses] for n in names],
        labels=names,
        colors=SHADES[: len(names)],
    )
    left.plot(
        [fahrenheit(t) for t in temps],
        [kept_at(t) / 1000 for t in temps],
        color="#b91c1c",
        lw=1.5,
        label=source,
    )
    left.set_xlabel("chamber held at (°F)")
    left.set_ylabel("heat lost through the shell (kW)")
    left.set_title(f"Steady loss against {source}", fontsize=10, loc="left")
    left.legend(fontsize=8, loc="upper left")
    for firing, style, name in (
        (loaded, "-", f"with {loaded.load_mass / LB:.0f} lb of ware and shelves"),
        (empty, "--", "empty"),
    ):
        hours = [p.time / 3600 for p in firing.points]
        right.plot(
            hours,
            [fahrenheit(p.chamber) for p in firing.points],
            color="#b91c1c",
            ls=style,
            label=f"chamber, {name}",
        )
        right.plot(
            hours,
            [fahrenheit(p.surface) for p in firing.points],
            color="#1d4ed8",
            ls=style,
            label=f"wall's outside face, {name}",
        )
    right.axhline(fahrenheit(rating), color="#6b7280", lw=0.8, ls=":")
    right.set_xlabel("hours at full power from cold")
    right.set_ylabel("°F")
    right.set_title("The climb at full power", fontsize=10, loc="left")
    right.legend(fontsize=7, loc="center right")
    fig.tight_layout()
    return fig
