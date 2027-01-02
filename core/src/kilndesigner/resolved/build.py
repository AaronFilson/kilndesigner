"""Build everything for one resolved kiln: its solid, drawings, heat chart and report.

``KINDS`` is the one place that knows every kind of kiln: what reads its file, builds its solid,
reports on it, draws its sheet and fires it. The command, the tests and the modelling scripts
(``scripts/modeling``) all go through it, so a new kind is one entry here.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import build123d as bd
import yaml
from matplotlib.figure import Figure

from kilndesigner.resolved import (
    bizen,
    bizen_drawing,
    bizen_heat,
    bizen_report,
    box_electric,
    box_electric_drawing,
    box_electric_heat,
    box_electric_report,
    box_gas,
    box_gas_drawing,
    box_gas_heat,
    box_gas_report,
    catenary,
    catenary_drawing,
    catenary_heat,
    catenary_report,
    chamber_kiln,
    chamber_kiln_drawing,
    chamber_kiln_heat,
    chamber_kiln_report,
    climbing,
    climbing_drawing,
    climbing_heat,
    climbing_report,
    crossdraft,
    crossdraft_drawing,
    crossdraft_heat,
    crossdraft_report,
    downdraft_fuel,
    downdraft_fuel_drawing,
    downdraft_fuel_heat,
    downdraft_fuel_report,
    drawing,
    elements,
    fast_fire,
    fast_fire_drawing,
    fast_fire_heat,
    fast_fire_report,
    gas_path,
    groundhog,
    groundhog_drawing,
    groundhog_heat,
    groundhog_report,
    heat,
    multi_directional,
    multi_directional_drawing,
    multi_directional_heat,
    multi_directional_report,
    phoenix,
    phoenix_drawing,
    phoenix_heat,
    phoenix_report,
    round_downdraft,
    round_downdraft_drawing,
    round_downdraft_heat,
    round_downdraft_report,
    round_electric,
    round_fuel,
    round_fuel_drawing,
    round_fuel_heat,
    round_fuel_report,
    round_open,
    round_open_drawing,
    round_open_heat,
    round_open_report,
    tube_kiln,
    tube_kiln_drawing,
    tube_kiln_heat,
    tube_kiln_report,
    updraft_box,
    updraft_box_drawing,
    updraft_car,
    updraft_car_drawing,
    updraft_heat,
    updraft_path,
    updraft_report,
    vault_updraft,
    vault_updraft_drawing,
    vault_updraft_heat,
    vault_updraft_report,
)
from kilndesigner.resolved import report as round_report
from kilndesigner.resolved.bizen import BizenKiln
from kilndesigner.resolved.bizen_report import BizenReport
from kilndesigner.resolved.box_electric import BoxElectricKiln
from kilndesigner.resolved.box_electric_report import BoxElectricReport
from kilndesigner.resolved.box_gas import BoxGasKiln
from kilndesigner.resolved.box_gas_report import BoxReport
from kilndesigner.resolved.catenary import CatenaryKiln
from kilndesigner.resolved.catenary_report import CatenaryReport
from kilndesigner.resolved.chamber_kiln import ChamberKiln
from kilndesigner.resolved.chamber_kiln_report import ChamberKilnReport
from kilndesigner.resolved.climbing import ClimbingKiln
from kilndesigner.resolved.climbing_report import ClimbingReport
from kilndesigner.resolved.crossdraft import CrossdraftKiln
from kilndesigner.resolved.crossdraft_report import CrossdraftReport
from kilndesigner.resolved.downdraft_fuel import DowndraftFuelKiln
from kilndesigner.resolved.downdraft_fuel_report import DowndraftFuelReport
from kilndesigner.resolved.fast_fire import FastFireKiln
from kilndesigner.resolved.fast_fire_report import FastFireReport
from kilndesigner.resolved.firing import Firing, SteadyLoss
from kilndesigner.resolved.groundhog import GroundhogKiln
from kilndesigner.resolved.groundhog_report import HogReport
from kilndesigner.resolved.model import Resolved, RoundElectricKiln, read
from kilndesigner.resolved.multi_directional import MultiDirectionalKiln
from kilndesigner.resolved.multi_directional_report import MultiDirectionalReport
from kilndesigner.resolved.phoenix import PhoenixKiln
from kilndesigner.resolved.phoenix_report import PhoenixReport
from kilndesigner.resolved.report import Report
from kilndesigner.resolved.round_downdraft import RoundDowndraftKiln
from kilndesigner.resolved.round_downdraft_report import RoundDowndraftReport
from kilndesigner.resolved.round_fuel import RoundFuelKiln
from kilndesigner.resolved.round_fuel_report import RoundFuelReport
from kilndesigner.resolved.round_open import RoundOpenKiln
from kilndesigner.resolved.round_open_report import RoundOpenReport
from kilndesigner.resolved.solid import Solid
from kilndesigner.resolved.tube_kiln import TubeKiln
from kilndesigner.resolved.tube_kiln_report import TubeKilnReport
from kilndesigner.resolved.updraft_box import UpdraftBoxKiln
from kilndesigner.resolved.updraft_car import UpdraftCarKiln
from kilndesigner.resolved.updraft_report import UpdraftReport
from kilndesigner.resolved.vault_updraft import VaultUpdraftKiln
from kilndesigner.resolved.vault_updraft_report import VaultUpdraftReport

logging.getLogger("build123d").setLevel(logging.WARNING)

type AnyReport = (
    Report
    | BoxReport
    | UpdraftReport
    | HogReport
    | FastFireReport
    | ClimbingReport
    | BizenReport
    | CrossdraftReport
    | CatenaryReport
    | BoxElectricReport
    | PhoenixReport
    | ChamberKilnReport
    | RoundFuelReport
    | RoundOpenReport
    | RoundDowndraftReport
    | TubeKilnReport
    | DowndraftFuelReport
    | VaultUpdraftReport
    | MultiDirectionalReport
)


@dataclass(frozen=True)
class Kind:
    """What the build asks of one kind of kiln. Each takes that kind's own model (and solid,
    and report), which is why they are typed loosely here."""

    model: type[Resolved]
    geometry: Callable[[Any], Any]  # the sizes worked from the model, refusing what can't be built
    solid: Callable[[Any], Solid[Any]]
    report: Callable[[Any, Any], AnyReport]
    sheet: Callable[[Any, Any], Figure]
    heat_chart: Callable[[Any, Any], Figure]
    loss: Callable[[Any, float], SteadyLoss]  # held at a chamber temperature (K)
    fire: Callable[[Any], Firing]  # full on from cold, loaded
    # Pa the draft has left over at a chamber temperature, burners full on: a fuel kiln's
    draft: Callable[[Any, float], float] | None = None
    # W/in² on the elements' surface: an electric kiln's
    surface_load: Callable[[Any], float] | None = None


KINDS: dict[str, Kind] = {
    "round-electric": Kind(
        RoundElectricKiln,
        round_electric.Geometry.of,
        round_electric.build,
        round_report.report,
        drawing.draw,
        round_report.heat_chart,
        heat.steady_loss,
        heat.fire_at_full_power,
        surface_load=lambda kiln: (
            elements.design(kiln, round_electric.Geometry.of(kiln)).surface_load_w_in2
        ),
    ),
    "box-gas": Kind(
        BoxGasKiln,
        box_gas.BoxGeometry.of,
        box_gas.build,
        box_gas_report.report,
        box_gas_drawing.draw,
        box_gas_report.heat_chart,
        box_gas_heat.steady_loss,
        box_gas_heat.fire,
        draft=lambda kiln, chamber: gas_path.gas_path(kiln, chamber).surplus,
    ),
    "updraft-car": Kind(
        UpdraftCarKiln,
        updraft_car.CarGeometry.of,
        updraft_car.build,
        updraft_report.report,
        updraft_car_drawing.draw,
        updraft_report.heat_chart,
        updraft_heat.steady_loss,
        updraft_heat.fire,
        draft=lambda kiln, chamber: updraft_path.gas_path(kiln, chamber).surplus,
    ),
    "updraft-box": Kind(
        UpdraftBoxKiln,
        updraft_box.BoxGeometry.of,
        updraft_box.build,
        updraft_report.report,
        updraft_box_drawing.draw,
        updraft_report.heat_chart,
        updraft_heat.steady_loss,
        updraft_heat.fire,
        draft=lambda kiln, chamber: updraft_path.gas_path(kiln, chamber).surplus,
    ),
    "groundhog": Kind(
        GroundhogKiln,
        groundhog.HogGeometry.of,
        groundhog.build,
        groundhog_report.report,
        groundhog_drawing.draw,
        groundhog_report.heat_chart,
        groundhog_heat.steady_loss,
        groundhog_heat.fire,
        # Its fire is what its chimney draws, so the path's losses take all the lift there is
        draft=lambda kiln, chamber: groundhog_heat.gas_path(kiln, chamber).left_over,
    ),
    "fast-fire": Kind(
        FastFireKiln,
        fast_fire.FastFireGeometry.of,
        fast_fire.build,
        fast_fire_report.report,
        fast_fire_drawing.draw,
        fast_fire_report.heat_chart,
        fast_fire_heat.steady_loss,
        fast_fire_heat.fire,
        # As the groundhog's: its fire is what its chimney draws
        draft=lambda kiln, chamber: fast_fire_heat.gas_path(kiln, chamber).left_over,
    ),
    "climbing": Kind(
        ClimbingKiln,
        climbing.ClimbingGeometry.of,
        climbing.build,
        climbing_report.report,
        climbing_drawing.draw,
        climbing_report.heat_chart,
        climbing_heat.steady_loss,
        climbing_heat.fire,
        draft=lambda kiln, chamber: climbing_heat.gas_path(kiln, chamber).left_over,
    ),
    "bizen": Kind(
        BizenKiln,
        bizen.BizenGeometry.of,
        bizen.build,
        bizen_report.report,
        bizen_drawing.draw,
        bizen_report.heat_chart,
        bizen_heat.steady_loss,
        bizen_heat.fire,
        draft=lambda kiln, chamber: bizen_heat.gas_path(kiln, chamber).left_over,
    ),
    "crossdraft": Kind(
        CrossdraftKiln,
        crossdraft.CrossdraftGeometry.of,
        crossdraft.build,
        crossdraft_report.report,
        crossdraft_drawing.draw,
        crossdraft_report.heat_chart,
        crossdraft_heat.steady_loss,
        crossdraft_heat.fire,
        draft=lambda kiln, chamber: crossdraft_heat.gas_path(kiln, chamber).surplus,
    ),
    "catenary": Kind(
        CatenaryKiln,
        catenary.CatenaryGeometry.of,
        catenary.build,
        catenary_report.report,
        catenary_drawing.draw,
        catenary_report.heat_chart,
        catenary_heat.steady_loss,
        catenary_heat.fire,
        draft=lambda kiln, chamber: catenary_heat.gas_path(kiln, chamber).surplus,
    ),
    "box-electric": Kind(
        BoxElectricKiln,
        box_electric.BoxElectricGeometry.of,
        box_electric.build,
        box_electric_report.report,
        box_electric_drawing.draw,
        box_electric_report.heat_chart,
        box_electric_heat.steady_loss,
        box_electric_heat.fire,
        surface_load=lambda kiln: box_electric_heat.design_elements(kiln).surface_load_w_in2,
    ),
    "phoenix": Kind(
        PhoenixKiln,
        phoenix.PhoenixGeometry.of,
        phoenix.build,
        phoenix_report.report,
        phoenix_drawing.draw,
        phoenix_report.heat_chart,
        phoenix_heat.steady_loss,
        phoenix_heat.fire,
        draft=lambda kiln, chamber: phoenix_heat.gas_path(kiln, chamber).left_over,
    ),
    "chamber-kiln": Kind(
        ChamberKiln,
        chamber_kiln.ChamberKilnGeometry.of,
        chamber_kiln.build,
        chamber_kiln_report.report,
        chamber_kiln_drawing.draw,
        chamber_kiln_report.heat_chart,
        chamber_kiln_heat.steady_loss,
        chamber_kiln_heat.fire,
        draft=chamber_kiln_heat.draft_surplus,
    ),
    "round-fuel": Kind(
        RoundFuelKiln,
        round_fuel.RoundFuelGeometry.of,
        round_fuel.build,
        round_fuel_report.report,
        round_fuel_drawing.draw,
        round_fuel_report.heat_chart,
        round_fuel_heat.steady_loss,
        round_fuel_heat.fire,
        draft=lambda kiln, chamber: round_fuel_heat.gas_path(kiln, chamber).left_over,
    ),
    "round-open": Kind(
        RoundOpenKiln,
        round_open.RoundOpenGeometry.of,
        round_open.build,
        round_open_report.report,
        round_open_drawing.draw,
        round_open_report.heat_chart,
        round_open_heat.steady_loss,
        round_open_heat.fire,
        draft=lambda kiln, chamber: round_open_heat.wood_path(kiln, chamber).left_over,
    ),
    "round-downdraft": Kind(
        RoundDowndraftKiln,
        round_downdraft.RoundDowndraftGeometry.of,
        round_downdraft.build,
        round_downdraft_report.report,
        round_downdraft_drawing.draw,
        round_downdraft_report.heat_chart,
        round_downdraft_heat.steady_loss,
        round_downdraft_heat.fire,
        draft=lambda kiln, chamber: round_downdraft_heat.coal_path(kiln, chamber).left_over,
    ),
    "tube-kiln": Kind(
        TubeKiln,
        tube_kiln.TubeKilnGeometry.of,
        tube_kiln.build,
        tube_kiln_report.report,
        tube_kiln_drawing.draw,
        tube_kiln_report.heat_chart,
        tube_kiln_heat.steady_loss,
        tube_kiln_heat.fire,
        draft=lambda kiln, chamber: tube_kiln_heat.wood_path(kiln, chamber).left_over,
    ),
    "downdraft-fuel": Kind(
        DowndraftFuelKiln,
        downdraft_fuel.DowndraftFuelGeometry.of,
        downdraft_fuel.build,
        downdraft_fuel_report.report,
        downdraft_fuel_drawing.draw,
        downdraft_fuel_report.heat_chart,
        downdraft_fuel_heat.steady_loss,
        downdraft_fuel_heat.fire,
        draft=downdraft_fuel_heat.draft_surplus,
    ),
    "vault-updraft": Kind(
        VaultUpdraftKiln,
        vault_updraft.VaultUpdraftGeometry.of,
        vault_updraft.build,
        vault_updraft_report.report,
        vault_updraft_drawing.draw,
        vault_updraft_report.heat_chart,
        vault_updraft_heat.steady_loss,
        vault_updraft_heat.fire,
        draft=lambda kiln, chamber: vault_updraft_heat.wood_path(kiln, chamber).left_over,
    ),
    "multi-directional": Kind(
        MultiDirectionalKiln,
        multi_directional.MultiDirectionalGeometry.of,
        multi_directional.build,
        multi_directional_report.report,
        multi_directional_drawing.draw,
        multi_directional_report.heat_chart,
        multi_directional_heat.steady_loss,
        multi_directional_heat.fire,
        draft=lambda kiln, chamber: multi_directional_heat.wood_path(kiln, chamber).left_over,
    ),
}


def kind_of(kiln: Resolved) -> Kind:
    """The kind a kiln's model is."""
    return next(kind for kind in KINDS.values() if type(kiln) is kind.model)


def varied(path: Path, changes: dict[str, str] | None = None, basis: str = "a variant") -> Resolved:
    """Read a resolved kiln of whichever kind its file says it is, with values changed:
    ``{"arch.rise": "6 in"}``. A changed value is a choice whose reason is ``basis``; a number
    stays a number where the file's value is one."""
    data = read(path)
    kind = data.get("kind")
    if kind not in KINDS:
        raise ValueError(f"{path.name}: no kind of kiln {kind!r}; there are: {', '.join(KINDS)}")
    for where, new in (changes or {}).items():
        section, key = where.split(".")
        value: Any = new
        # A value the file leaves out (an optional one) is set as written
        if isinstance(data[section].get(key, {}).get("value"), int | float):
            value = float(new) if "." in new else int(new)
        data[section][key] = {"value": value, "choice": basis}
    return KINDS[kind].model.model_validate(data)


def loads(text: str, *, label: str = "<yaml>") -> Resolved:
    """Parse a resolved kiln YAML string into its typed ``schema: 3`` model."""
    data: dict[str, Any] = yaml.safe_load(text)
    data["schema_version"] = data.pop("schema", None)
    kind = data.get("kind")
    if kind not in KINDS:
        raise ValueError(f"{label}: no kind of kiln {kind!r}; there are: {', '.join(KINDS)}")
    return KINDS[kind].model.model_validate(data)


def load(path: Path) -> Resolved:
    """Read a resolved kiln of whichever kind its file says it is."""
    return varied(path)


def geometry(kiln: Resolved) -> Any:
    """A kiln's sizes as its kind works them, without building anything."""
    return kind_of(kiln).geometry(kiln)


def solid(kiln: Resolved) -> Solid[Any]:
    """A kiln's solid, whatever its kind."""
    return kind_of(kiln).solid(kiln)


def _work(kiln: Resolved) -> tuple[AnyReport, bd.Compound, Figure, Figure]:
    """The report, the solid, the sheet and the heat chart of a kiln of any kind."""
    kind = kind_of(kiln)
    built = kind.solid(kiln)
    result = kind.report(kiln, built)
    sheet = kind.sheet(kiln, built)
    return result, built.compound, sheet, kind.heat_chart(kiln, result)


def build_kiln(design: Path, out: Path) -> tuple[AnyReport, list[Path]]:
    """Read ``design``, write its files under ``out`` and return the report and the files."""
    result, compound, sheet, heat_figure = _work(load(design))
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for suffix in ("png", "pdf", "svg"):
        path = out / f"drawing.{suffix}"
        sheet.savefig(path)
        written.append(path)
    chart = out / "heat.png"
    heat_figure.savefig(chart)
    step = out / "kiln.step"
    bd.export_step(compound, str(step))
    text = out / "report.md"
    text.write_text(result.markdown(), encoding="utf-8")
    data = out / "report.json"
    data.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    return result, [*written, chart, step, text, data]
