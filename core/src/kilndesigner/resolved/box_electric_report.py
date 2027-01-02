"""Engineering report, Olsen p.256 sizing & NEC checks, and firing chart for box electric kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import box_electric_heat, elements
from kilndesigner.resolved.box_electric import (
    BoxElectricGeometry,
    BoxElectricKiln,
    BoxElectricSolid,
)
from kilndesigner.resolved.box_electric_heat import BoxElementDesign
from kilndesigner.resolved.doors import (
    DoorCheckResult,
    HingedDoorSpec,
    check_hinged_door,
)
from kilndesigner.resolved.firing import Firing, SteadyLoss
from kilndesigner.resolved.model import Value
from kilndesigner.resolved.report import (
    FT3,
    IN,
    Check,
    chart,
    climb_text,
    cone_check,
    fahrenheit,
    firing_dict,
    size_check,
    within_check,
)
from kilndesigner.units import si
from kilndesigner.v2.codes import (
    NecBranchCircuit,
    SlabSpallingCheck,
    evaluate_slab_spalling,
    size_nec_branch_circuit,
)


@dataclass(frozen=True)
class BoxElectricReport:
    kiln: BoxElectricKiln
    geometry: BoxElectricGeometry
    checks: tuple[Check, ...]
    rules: tuple[Check, ...]
    loss: SteadyLoss
    design: BoxElementDesign
    firing: Firing
    empty: Firing
    door_check: DoorCheckResult | None = None
    nec_circuit: NecBranchCircuit | None = None
    slab_spalling: SlabSpallingCheck | None = None

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        el = self.design
        rating = self.loss.chamber
        out: dict[str, Any] = {
            "name": self.kiln.name,
            "geometry": {
                "outside_width_m": g.outside_width,
                "body_depth_m": g.body_depth,
                "top_m": g.top,
                "chamber_volume_m3": g.chamber_volume,
                "heated_area_m2": g.heated_area,
            },
            "checks": [asdict(c) for c in self.checks],
            "rules": [asdict(c) for c in self.rules],
            "steady_loss": {
                "chamber_K": rating,
                "total_W": self.loss.total,
                "parts_W": {k: v.heat_flow for k, v in self.loss.parts.items()},
                "outside_face_K": {k: v.surface for k, v in self.loss.parts.items()},
            },
            "elements": asdict(el),
            "firing": firing_dict(self.firing),
            "firing_empty": firing_dict(self.empty),
            "choices": [
                {"path": p, "value": v.value, "why": v.choice} for p, v in self.kiln.choices()
            ],
        }
        if self.door_check is not None:
            out["door_check"] = self.door_check.to_dict()
        if self.nec_circuit is not None:
            out["nec_circuit"] = self.nec_circuit.to_dict()
        if self.slab_spalling is not None:
            out["slab_spalling"] = self.slab_spalling.to_dict()
        return out

    def markdown(self) -> str:
        loss, el = self.loss, self.design
        table = "| {} | {} | {} | {} | {} |"
        lines = [
            f"# {self.kiln.name}",
            "",
            "## Checked against what the source prints",
            "",
            "| Check | Printed | Model | Verdict | Note |",
            "|---|---|---|---|---|",
            *(table.format(c.name, c.printed, c.model, c.verdict, c.note) for c in self.checks),
            "",
            "## Checked against published rules and electrical limits",
            "",
            "| Check | Rule | Model | Verdict | Note |",
            "|---|---|---|---|---|",
            *(table.format(c.name, c.printed, c.model, c.verdict, c.note) for c in self.rules),
            "",
            f"## Heat lost with the chamber held at {fahrenheit(loss.chamber):.0f} °F",
            "",
            "| Part | Loss | Outside face | Between its layers |",
            "|---|---|---|---|",
            *(
                f"| {name} | {r.heat_flow:.0f} W | {fahrenheit(r.surface):.0f} °F | "
                + (", ".join(f"{fahrenheit(t):.0f} °F" for t in r.interfaces) or "one layer")
                + " |"
                for name, r in loss.parts.items()
            ),
            f"| total | {loss.total:.0f} W | | |",
            "",
            "## Elements and supply",
            "",
            f"- {el.power_w / 1000:.2f} kW on {el.voltage_v:.0f} V {el.phase}-phase: "
            f"line current {el.line_current_a:.1f} A, "
            f"NEC 125% = {el.nec_continuous_a:.1f} A -> {el.breaker_a} A breaker.",
            f"- {el.coil_count} coils ({el.branches} parallel branches of {el.in_series}), "
            f"{el.coil_power_w:.0f} W at {el.coil_voltage_v:.1f} V each "
            f"({el.resistance_hot_ohm:.2f} Ω hot).",
            f"- Surface load {el.surface_load_w_in2:.1f} W/in², pitch ratio {el.pitch_ratio:.2f}; "
            f"Olsen p.256 {el.kw_per_ft3:.2f} kW/ft³, {el.w_per_in2_wall:.1f} W/in² wall.",
            *(
                (
                    f"- NEC branch circuit: {self.nec_circuit.breaker_amps} A breaker, "
                    f"{self.nec_circuit.conductor_awg} Cu "
                    f"({self.nec_circuit.continuous_current_a:.1f} A continuous).",
                )
                if self.nec_circuit is not None
                else ()
            ),
            "",
            *(
                (
                    "## Concrete slab spalling check",
                    "",
                    f"- Risk: **{self.slab_spalling.spalling_risk}**"
                    + (
                        f" at {self.slab_spalling.underside_temp_c:.1f} °C"
                        if self.slab_spalling.underside_temp_c is not None
                        else ""
                    ),
                    *(f"  - {n}" for n in self.slab_spalling.notes),
                    "",
                )
                if self.slab_spalling is not None
                else ()
            ),
            "## Fired at full power from cold",
            "",
            f"- {climb_text(self.firing)}",
            f"- {climb_text(self.empty)}",
            "",
            *(
                ("## Door mechanics & clearances", "", self.door_check.markdown(), "")
                if self.door_check is not None
                else ()
            ),
            "## Chosen, not from a source",
            "",
            *(f"- `{path}` = {v.value}: {v.choice}" for path, v in self.kiln.choices()),
            "",
        ]
        return "\n".join(lines)


def _brick_limits(kiln: BoxElectricKiln, loss: SteadyLoss) -> list[Check]:
    rating = loss.chamber
    checks_in: list[tuple[str, Value, float]] = [
        ("walls", kiln.chamber.material, rating),
        ("roof", kiln.roof.material, rating),
        ("floor", kiln.floor.material, rating),
        ("door", kiln.door.material, rating),
    ]
    if kiln.chamber.backup_material is not None and loss.parts["side walls"].interfaces:
        checks_in.append(
            ("walls' backup", kiln.chamber.backup_material, loss.parts["side walls"].interfaces[0])
        )
    if kiln.roof.backup_material is not None and loss.parts["roof"].interfaces:
        checks_in.append(
            ("roof's backup", kiln.roof.backup_material, loss.parts["roof"].interfaces[0])
        )
    if kiln.floor.backup_material is not None and loss.parts["floor"].interfaces:
        checks_in.append(
            ("floor's backup", kiln.floor.backup_material, loss.parts["floor"].interfaces[0])
        )
    out: list[Check] = []
    for part, val, hottest in checks_in:
        limit = library.material(val.text()).max_service_temperature
        if limit is not None:
            lim_k = si(limit, "K")
            out.append(
                Check(
                    f"Brick limit, {part}",
                    f"at {fahrenheit(hottest):.0f} °F",
                    f"{val.text()} to {fahrenheit(lim_k):.0f} °F",
                    "agrees" if lim_k >= hottest - 1e-6 else "differs",
                    "Service limit against steady temperature.",
                )
            )
    return out


def report(
    kiln: BoxElectricKiln,
    solid: BoxElectricSolid,
    *,
    limit_hours: float = 24.0,
) -> BoxElectricReport:
    """Evaluate printed checks, electrical rules, and Cone 10 climb for box electric kilns."""
    g = solid.geometry
    p = kiln.printed
    rating = kiln.rating.temperature.kelvin()
    loss = box_electric_heat.steady_loss(kiln, rating)
    el = box_electric_heat.design_elements(kiln)
    nec_circuit = size_nec_branch_circuit(el.power_w, el.voltage_v, el.phase)
    slab_spalling = (
        evaluate_slab_spalling(loss.parts["floor"].surface - 273.15, is_concrete_slab=True)
        if "floor" in loss.parts
        else None
    )
    fired = box_electric_heat.fire(kiln, limit_hours=limit_hours)
    empty = box_electric_heat.fire(kiln, loaded=False, limit_hours=limit_hours)

    checks: list[Check] = []
    if p.volume is not None:
        checks.append(
            size_check(
                "Chamber volume",
                si(p.volume.quantity("[length] ** 3"), "ft**3"),
                g.chamber_volume / FT3,
                "cu ft",
                "Inside volume.",
            )
        )
    if p.outside_width is not None:
        checks.append(
            size_check(
                "Outside width",
                p.outside_width.metres() / IN,
                g.outside_width / IN,
                "in",
                "Across outer walls.",
            )
        )
    if p.outside_depth is not None:
        checks.append(
            size_check(
                "Outside depth",
                p.outside_depth.metres() / IN,
                g.body_depth / IN,
                "in",
                "Front outer door to back.",
            )
        )
    if p.power is not None:
        checks.append(
            size_check(
                "Input power",
                si(p.power.quantity("[power]"), "W"),
                g.power,
                "W",
                "Rated element power.",
            )
        )
    if p.breaker is not None:
        checks.append(
            size_check(
                "NEC breaker",
                p.breaker.number(),
                float(el.breaker_a),
                "A",
                "NEC 210.20(A) 125% continuous.",
            )
        )

    rules: list[Check] = [
        within_check(
            "Wire surface load",
            1.0,
            elements.MAX_SURFACE_LOAD,
            el.surface_load_w_in2,
            "W/in²",
            "Kanthal wire surface load limit (<= 17.5 W/in²).",
        ),
        within_check(
            "Coil winding ratio",
            elements.COIL_RATIO[0],
            elements.COIL_RATIO[1],
            g.coil_ratio,
            "ID/d",
            "Standard Kanthal winding arbor ratio (5.0–6.0).",
        ),
        within_check(
            "Coil stretch pitch ratio",
            elements.PITCH_RATIO[0],
            elements.PITCH_RATIO[1],
            el.pitch_ratio,
            "pitch/d",
            "Coil pitch inside refractory grooves (2.0–4.0).",
        ),
        within_check(
            "Heated wall power density",
            2.0,
            12.0,
            el.w_per_in2_wall,
            "W/in²",
            "Olsen p.256 watts per square inch of heated wall.",
        ),
        Check(
            "Holds its rated temperature",
            f"power > {loss.total / 1000:.1f} kW",
            f"{g.power / 1000:.1f} kW",
            "agrees" if g.power > loss.total else "differs",
            "Input power minus shell steady loss.",
        ),
        Check(
            "NEC branch circuit",
            f"NEC 210.20(A) 125% = {nec_circuit.continuous_current_a:.1f} A "
            f"({nec_circuit.conductor_awg} Cu)",
            f"{el.breaker_a} A breaker (codes: {nec_circuit.breaker_amps} A)",
            "agrees" if el.breaker_a == nec_circuit.breaker_amps else "differs",
            "NEC 210.20(A) / 240.6(A) / Table 310.16 Cu (docs/research/electrical-supply.md §2.2).",
        ),
        cone_check(
            kiln.rating.cone.text(), fired, empty, "Full power from cold with ware and shelves."
        ),
        *_brick_limits(kiln, loss),
    ]
    door_check = check_hinged_door(
        HingedDoorSpec(
            door_width_m=g.door_width,
            door_height_m=g.door_height,
            door_thickness_m=g.door_thickness,
            door_material=kiln.door.material.text(),
            frame_section=g.frame_angle,
            hinge_count=3 if g.door_height < 1.2 else 4,
            hinge_length_m=min(9.0 * IN, 0.25 * g.door_height),
            seal_distance_m=g.wall,
            gasket_thickness_m=g.door_gasket,
            backup_thickness_m=g.door_backup,
            backup_material=(
                kiln.door.backup_material.text() if kiln.door.backup_material is not None else None
            ),
        )
    )
    return BoxElectricReport(
        kiln,
        g,
        tuple(checks),
        tuple(rules),
        loss,
        el,
        fired,
        empty,
        door_check=door_check,
        nec_circuit=nec_circuit,
        slab_spalling=slab_spalling,
    )


def heat_chart(kiln: BoxElectricKiln, res: BoxElectricReport) -> Figure:
    return chart(
        lambda t: box_electric_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        res.loss.chamber,
        res.firing,
        res.empty,
        lambda _t: res.firing.power,
        "the elements' power",
    )
