"""The API's routes: designs, their versions, and builds."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import AsyncIterator, Callable
from pathlib import Path, PurePath
from typing import Annotated, Any

import anyio.to_thread
import yaml
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from kilndesigner import Kiln, dump_design, parse_design, results
from kilndesigner.build import build_key, design_document
from kilndesigner.castable import CastableError, ingredients, mix_analysis
from kilndesigner.cones import cone_names, cone_rates
from kilndesigner.design2 import Design as Design2
from kilndesigner.design2 import parse as parse_design2
from kilndesigner.design2.follows import link, own_paths
from kilndesigner.design2.loader import worked_in
from kilndesigner.gas import gas_data, named_model
from kilndesigner.library import UnknownEntryError, alloys, materials
from kilndesigner.report import Report
from kilndesigner.results import WallHeatmap, read_summary
from kilndesigner.simulation import FiringPoint, FiringResult, SimulationError, SwitchOverChart
from kilndesigner.slow import SlowFiring, slow_firing
from kilndesigner.templates import templates
from kilndesigner.units import UnitError, parse_quantity, si
from kilndesigner.v2 import KilnSpec, NotModelledError, design_spec, from_design, v2_build_key
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR
from kilndesigner_api import db, schemas
from kilndesigner_api.jobs import JobRunner
from kilndesigner_api.settings import Settings
from kilndesigner_api.tasks import build_dir, simulation_dir

router = APIRouter(
    prefix="/api",
    responses={422: {"model": schemas.InvalidDesign, "description": "The design is not valid"}},
)


class InvalidDesignError(Exception):
    def __init__(self, problems: list[schemas.Problem]) -> None:
        self.problems = problems


def read_design(body: schemas.DesignInput) -> tuple[Kiln, str]:
    """Validate a design, returning it with the YAML to store. A castable mix the engine can't
    work out is refused here, with where it is, rather than failing its build later."""
    try:
        if body.source is not None:
            kiln, source = parse_design(body.source), body.source
        else:
            kiln = Kiln.model_validate(body.document)
            source = dump_design(kiln)
    except yaml.YAMLError as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=f"not valid YAML: {e}")]) from e
    except ValidationError as e:
        problems = [schemas.Problem(loc=list(p["loc"]), msg=p["msg"]) for p in e.errors()]
        raise InvalidDesignError(problems) from e  # pydantic wraps a UnitError in this too
    problems: list[schemas.Problem] = []
    known = set(materials()) | {m.id for m in kiln.castables or []}
    for face in ("walls", "floor", "roof", "door"):
        for i, layer in enumerate(getattr(kiln.lining, face) or []):
            if layer.material not in known:
                problems.append(
                    schemas.Problem(
                        loc=["lining", face, i, "material"],
                        msg=f"no material or castable called {layer.material!r}",
                    )
                )
    for i, mix in enumerate(kiln.castables or []):
        try:
            mix_analysis(kiln, mix)
        except CastableError as e:
            problems.append(schemas.Problem(loc=["castables", i], msg=str(e)))
    electric, gas = kiln.heat.electric, kiln.heat.gas
    if electric is not None and electric.alloy not in alloys():
        problems.append(
            schemas.Problem(
                loc=["heat", "electric", "alloy"], msg=f"no alloy called {electric.alloy!r}"
            )
        )
    if gas is not None and gas.burners.model is not None:
        # Named as the engine matches them: the end of a name, among the burners of that type
        kind = gas.burners.type
        if named_model(kind, gas.burners.model) is None:
            names = (
                list(gas_data()["venturi_burners"]["models"])
                if kind == "venturi"
                else [f"Ward {m}" for m in gas_data()["power_burners"]["models"]]
            )
            problems.append(
                schemas.Problem(
                    loc=["heat", "gas", "burners", "model"],
                    msg=(
                        f"no {kind} burner called {gas.burners.model!r}; the "
                        f"library has: {', '.join(names)}"
                    ),
                )
            )
    if problems:
        raise InvalidDesignError(problems)
    return kiln, source


async def _session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as s:
        yield s


def _runner(request: Request) -> JobRunner:
    return request.app.state.runner


def _settings(request: Request) -> Settings:
    return request.app.state.settings


Session = Annotated[AsyncSession, Depends(_session)]
Runner = Annotated[JobRunner, Depends(_runner)]
AppSettings = Annotated[Settings, Depends(_settings)]


async def _load(s: AsyncSession, design_id: uuid.UUID) -> db.Design:
    design = await s.scalar(
        select(db.Design)
        .where(db.Design.id == design_id)
        .options(selectinload(db.Design.versions))
        .execution_options(populate_existing=True)  # pick up server defaults after a commit
    )
    if design is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such design")
    return design


def _out(design: db.Design) -> schemas.Design:
    return schemas.Design(
        id=design.id,
        name=design.name,
        created_at=design.created_at,
        updated_at=design.updated_at,
        versions=[schemas.VersionSummary.model_validate(v) for v in design.versions],
        latest=schemas.Version.model_validate(design.versions[-1]),
    )


FILES_MISSING = (
    "its files are no longer in the data folder (it was cleared, or another setup shares this "
    "database)"
)


async def _get_build(s: AsyncSession, settings: Settings, key: str) -> db.Build | None:
    """A build, marked failed if it finished but its files have gone, so it can be built again."""
    build = await s.get(db.Build, key)
    if build is not None and build.status == db.BuildStatus.done:
        folder = build_dir(settings.data_dir, key)
        if not all((folder / name).is_file() for name in build.files):
            build.status, build.error = db.BuildStatus.failed, FILES_MISSING
            await s.commit()
    return build


def _new_version(
    design: db.Design,
    number: int,
    schema_version: int,
    document: dict[str, Any],
    source: str,
    key: str,
) -> db.DesignVersion:
    return db.DesignVersion(
        design=design,
        number=number,
        schema_version=schema_version,
        document=document,
        source=source,
        build_key=key,
    )


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/schema")
async def design_schema() -> dict[str, Any]:
    """The design file's JSON Schema: the generated forms are built from it."""
    return Kiln.model_json_schema(by_alias=True)


@router.get("/templates")
async def list_templates() -> list[schemas.Template]:
    """The kinds of kiln a design can start from, each a complete design."""
    return [
        schemas.Template(
            id=t.id,
            title=t.title,
            description=t.description,
            document=design_document(t.kiln),
            source=t.source,
        )
        for t in templates()
    ]


@router.get("/library")
async def library() -> schemas.Library:
    """What the forms offer: the materials library, alloys, cones and burners."""
    gas = gas_data()
    burners = [
        schemas.LibraryEntry(id=name, name=f"{name} (venturi)")
        for name in gas["venturi_burners"]["models"]
    ] + [
        schemas.LibraryEntry(id=name, name=f"Ward {name} (power)")
        for name in gas["power_burners"]["models"]
    ]
    return schemas.Library(
        materials=[
            schemas.LibraryMaterial(
                id=m.id, name=m.name, kind=m.kind, max_service=m.max_service, density=m.density
            )
            for m in materials().values()
        ],
        ingredients=[
            schemas.LibraryIngredient(
                id=i.id, name=i.name, role=i.role, needs_density=i.density is None
            )
            for i in ingredients().values()
        ],
        alloys=[schemas.LibraryEntry(id=a.id, name=a.name) for a in alloys().values()],
        cones=list(cone_names()),
        cone_rates={c: list(cone_rates(c)) for c in cone_names()},
        burners=burners,
    )


@router.post("/designs/check")
async def check_design(body: schemas.DesignInput) -> schemas.CheckedDesign:
    """Check a design without saving it, and return it as both a document and YAML: the form and
    the YAML tab trade the design through here."""
    _, _, document, source, _ = read_any_design(body)
    return schemas.CheckedDesign(document=document, source=source)


@router.get("/designs")
async def list_designs(s: Session) -> list[schemas.DesignSummary]:
    rows = await s.scalars(select(db.Design).order_by(db.Design.updated_at.desc()))
    return [schemas.DesignSummary.model_validate(d) for d in rows]


@router.post("/designs", status_code=status.HTTP_201_CREATED)
async def create_design(body: schemas.DesignInput, s: Session) -> schemas.Design:
    schema_version, name, document, source, key = read_any_design(body)
    design = db.Design(name=name)
    s.add(_new_version(design, 1, schema_version, document, source, key))
    await s.commit()
    return _out(await _load(s, design.id))


@router.get("/designs/{design_id}")
async def get_design(design_id: uuid.UUID, s: Session) -> schemas.Design:
    return _out(await _load(s, design_id))


@router.delete("/designs/{design_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_design(design_id: uuid.UUID, s: Session) -> None:
    await s.delete(await _load(s, design_id))
    await s.commit()


@router.post("/designs/{design_id}/versions")
async def save_version(
    design_id: uuid.UUID, body: schemas.DesignInput, s: Session
) -> schemas.Design:
    """Save a new version. Saving the latest version again, unchanged, adds nothing."""
    schema_version, name, document, source, key = read_any_design(body)
    design = await _load(s, design_id)
    latest = design.versions[-1]
    if source == latest.source:
        return _out(design)
    design.name, design.updated_at = name, db.now()
    s.add(_new_version(design, latest.number + 1, schema_version, document, source, key))
    await s.commit()
    return _out(await _load(s, design_id))


@router.get("/designs/{design_id}/versions/{number}")
async def get_version(design_id: uuid.UUID, number: int, s: Session) -> schemas.Version:
    version = await s.scalar(
        select(db.DesignVersion).where(
            db.DesignVersion.design_id == design_id, db.DesignVersion.number == number
        )
    )
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such version")
    return schemas.Version.model_validate(version)


@router.post("/builds/{key}", status_code=status.HTTP_202_ACCEPTED)
async def start_build(key: str, s: Session, runner: Runner, settings: AppSettings) -> schemas.Build:
    """Build a design version by its build key. A build already made is returned as it is."""
    known = await s.scalar(
        select(func.count()).select_from(db.DesignVersion).where(db.DesignVersion.build_key == key)
    )
    if not known:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no design version has this build key")
    build = await _get_build(s, settings, key)
    if build is None:
        build = db.Build(key=key, status=db.BuildStatus.queued, files=[], notes=[])
        s.add(build)
    elif build.status == db.BuildStatus.failed:
        build.status, build.error, build.finished_at = db.BuildStatus.queued, None, None
    else:
        return schemas.Build.model_validate(build)
    await s.commit()
    await s.refresh(build)
    queued = schemas.Build.model_validate(build)
    await runner.submit_build(key)
    return queued


@router.get("/builds/{key}")
async def get_build(key: str, s: Session, settings: AppSettings) -> schemas.Build:
    build = await _get_build(s, settings, key)
    if build is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not built")
    return schemas.Build.model_validate(build)


@router.get("/builds/{key}/report")
async def build_report(key: str, s: Session, settings: AppSettings) -> Report:
    """The build's report, with its working and findings."""
    build = await _get_build(s, settings, key)
    if build is None or build.status != db.BuildStatus.done or "report.json" not in build.files:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no report")
    path = build_dir(settings.data_dir, key) / "report.json"
    return Report.model_validate_json(path.read_bytes())


@router.get("/builds/{key}/v2-report")
async def build_v2_report(key: str, s: Session, settings: AppSettings) -> dict[str, Any]:
    """The v2 build's report, with statics, heat, units, missing fields, and working."""
    build = await _get_build(s, settings, key)
    if build is None or build.status != db.BuildStatus.done or "v2-report.json" not in build.files:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no v2 report")
    path = build_dir(settings.data_dir, key) / "v2-report.json"
    data: dict[str, Any] = json.loads(path.read_bytes())
    return data


def _has_simulation_files(folder: Path) -> bool:
    return (folder / results.SUMMARY).is_file() or (folder / results.V2_SUMMARY).is_file()


async def _done_simulation(s: AsyncSession, settings: Settings, key: str) -> Path:
    """The folder of a finished simulation, or 404."""
    sim = await s.get(db.Simulation, key)
    folder = simulation_dir(settings.data_dir, key)
    if sim is None or sim.status != db.BuildStatus.done or not _has_simulation_files(folder):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no finished simulation")
    return folder


@router.post("/simulations/{key}", status_code=status.HTTP_202_ACCEPTED)
async def start_simulation(
    key: str, s: Session, runner: Runner, settings: AppSettings
) -> schemas.Simulation:
    """Simulate a firing of a design version, by its build key. A finished run is returned."""
    known = await s.scalar(
        select(func.count()).select_from(db.DesignVersion).where(db.DesignVersion.build_key == key)
    )
    if not known:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no design version has this build key")
    sim = await s.get(db.Simulation, key)
    if sim is not None and sim.status == db.BuildStatus.done:
        if _has_simulation_files(simulation_dir(settings.data_dir, key)):
            return schemas.Simulation.model_validate(sim)
        sim.status = db.BuildStatus.failed  # its files have gone: run it again
    if sim is None:
        sim = db.Simulation(key=key)
        s.add(sim)
    elif sim.status == db.BuildStatus.failed:
        sim.status, sim.error, sim.finished_at = db.BuildStatus.queued, None, None
    else:
        return schemas.Simulation.model_validate(sim)
    await s.commit()
    await s.refresh(sim)
    queued = schemas.Simulation.model_validate(sim)
    await runner.submit_simulation(key)
    return queued


@router.get("/simulations/{key}")
async def get_simulation(key: str, s: Session) -> schemas.Simulation:
    sim = await s.get(db.Simulation, key)
    if sim is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not simulated")
    return schemas.Simulation.model_validate(sim)


@router.get("/simulations/{key}/result")
async def simulation_result(key: str, s: Session, settings: AppSettings) -> FiringResult:
    """The firing's summary, with its working and findings (every step's point is included)."""
    return read_summary(await _done_simulation(s, settings, key))


@router.get("/simulations/{key}/series")
async def simulation_series(
    key: str,
    s: Session,
    settings: AppSettings,
    max_points: Annotated[int, Query(ge=2, le=20_000)] = 500,
) -> list[FiringPoint]:
    """The firing through time, read from Parquet with DuckDB, thinned to ``max_points``."""
    return results.series(await _done_simulation(s, settings, key), max_points)


@router.get("/simulations/{key}/v2/result")
async def simulation_v2_result(
    key: str, s: Session, settings: AppSettings
) -> results.V2FiringSummary:
    """The v2 firing's summary, energy breakdown, events, and step count."""
    folder = await _done_simulation(s, settings, key)
    if not (folder / results.V2_SUMMARY).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no v2 firing result")
    return results.read_v2_summary(folder)


@router.get("/simulations/{key}/v2/series")
async def simulation_v2_series(
    key: str,
    s: Session,
    settings: AppSettings,
    max_points: Annotated[int, Query(ge=2, le=20_000)] = 500,
) -> list[results.V2FiringPoint]:
    """The v2 firing through time, read from Parquet with DuckDB, thinned to ``max_points``."""
    folder = await _done_simulation(s, settings, key)
    if not (folder / results.V2_SERIES).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no v2 firing series")
    return results.read_v2_series(folder, max_points)


@router.get("/simulations/{key}/heatmap")
async def simulation_heatmap(
    key: str,
    s: Session,
    settings: AppSettings,
    max_times: Annotated[int, Query(ge=2, le=2_000)] = 200,
) -> WallHeatmap:
    """Each wall's temperatures through its thickness and through time, for the 3D heatmap."""
    return results.heatmap(await _done_simulation(s, settings, key), max_times)


@router.get("/simulations/{key}/switchover")
async def simulation_switchover(key: str, s: Session, settings: AppSettings) -> SwitchOverChart:
    """A hybrid's firing time and cost against its hand-over temperature."""
    path = await _done_simulation(s, settings, key) / "switchover.json"
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no switch-over chart for this kiln")
    return SwitchOverChart.model_validate_json(path.read_bytes())


def _slow(document: dict[str, Any], time: str, soak: str) -> SlowFiring:
    """Work out a slow firing, without each step's points (the CLI's slow.json leaves them out
    too): two firings are simulated, so it runs off the event loop."""
    hours = si(parse_quantity(time, "[time]"), "hour")
    soak_h = si(parse_quantity(soak, "[time]"), "hour")
    result = slow_firing(Kiln.model_validate(document), hours, soak_h)
    return result.model_copy(
        update={
            k: f.model_copy(update={"points": []})
            for k, f in (("firing", result.firing), ("quickest", result.quickest))
            if f is not None
        }
    )


@router.post("/simulations/{key}/slow", responses={400: {"description": "Refused, with why"}})
async def slow_firing_route(key: str, body: schemas.SlowFiringRequest, s: Session) -> SlowFiring:
    """Fire a design version slowly over a time the user chooses, and see what it takes against
    the sources' slow firings (``kilndesigner slow``). Worked out on request, not stored."""
    document = await s.scalar(
        select(db.DesignVersion.document).where(db.DesignVersion.build_key == key).limit(1)
    )
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no design version has this build key")
    try:
        return await anyio.to_thread.run_sync(_slow, document, body.time, body.soak)
    except (UnknownEntryError, CastableError, SimulationError, UnitError) as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e


@router.get("/builds/{key}/files/{name:path}", response_class=FileResponse)
async def build_file(key: str, name: str, s: Session, settings: AppSettings) -> FileResponse:
    """A file the build wrote, by its path in the build: ``plans.pdf``, ``drawings/view-1.svg``.
    Only the paths the build recorded can be fetched."""
    build = await _get_build(s, settings, key)
    if build is None or build.status != db.BuildStatus.done or name not in build.files:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such file")
    return FileResponse(build_dir(settings.data_dir, key) / name, filename=PurePath(name).name)


def _design2_dir() -> Path:
    configured = os.environ.get("KILNDESIGNER_EXAMPLES")
    return Path(configured) / "design2" if configured else DEFAULT_DESIGN2_DIR


def _design2_folder() -> Path | None:
    d2 = _design2_dir()
    return d2 if d2.is_dir() else None


def _parse_v2_example_meta(path: Path, text: str) -> tuple[str, str] | None:
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    raw = yaml.load(text, Loader=loader)
    if not isinstance(raw, dict) or raw.get("mode") != "reference":
        return None
    ref = raw.get("reference")
    kiln_id = ref.get("kiln") if isinstance(ref, dict) and ref.get("kiln") else path.stem
    name = raw.get("name")
    return str(kiln_id), name if isinstance(name, str) else path.stem


def _parse_v2_template_meta(path: Path, text: str) -> tuple[str, str] | None:
    if not path.name.startswith("template-"):
        return None
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    raw = yaml.load(text, Loader=loader)
    if not isinstance(raw, dict) or raw.get("mode") != "user":
        return None
    name = raw.get("name")
    return path.stem, name if isinstance(name, str) else path.stem


def _list_v2_files(
    folder: Path,
    meta_fn: Callable[[Path, str], tuple[str, str] | None],
) -> list[schemas.V2ExampleSummary]:
    if not folder.is_dir():
        return []
    out: list[schemas.V2ExampleSummary] = []
    for path in sorted(folder.glob("*.yaml")):
        meta = meta_fn(path, path.read_text(encoding="utf-8"))
        if meta is None:
            continue
        item_id, name = meta
        out.append(schemas.V2ExampleSummary(id=item_id, name=name))
    return out


def _get_v2_file(
    folder: Path,
    item_id: str,
    meta_fn: Callable[[Path, str], tuple[str, str] | None],
) -> schemas.V2ExampleDetail | None:
    if (
        not item_id
        or "/" in item_id
        or "\\" in item_id
        or ".." in item_id
        or "\x00" in item_id
        or not folder.is_dir()
    ):
        return None
    base = folder.resolve()
    candidate = (folder / f"{item_id}.yaml").resolve()
    if not candidate.is_relative_to(base) or candidate.parent != base or not candidate.is_file():
        return None
    source = candidate.read_text(encoding="utf-8")
    meta = meta_fn(candidate, source)
    if meta is None:
        return None
    parsed_id, name = meta
    return schemas.V2ExampleDetail(id=parsed_id, name=name, source=source)


def _list_v2_examples(folder: Path) -> list[schemas.V2ExampleSummary]:
    return _list_v2_files(folder, _parse_v2_example_meta)


def _get_v2_example(folder: Path, example_id: str) -> schemas.V2ExampleDetail | None:
    return _get_v2_file(folder, example_id, _parse_v2_example_meta)


def _list_v2_templates(folder: Path) -> list[schemas.V2ExampleSummary]:
    return _list_v2_files(folder, _parse_v2_template_meta)


def _get_v2_template(folder: Path, template_id: str) -> schemas.V2ExampleDetail | None:
    if not template_id.startswith("template-"):
        return None
    return _get_v2_file(folder, template_id, _parse_v2_template_meta)


def _is_v2_input(body: schemas.DesignInput) -> bool:
    if body.document is not None:
        return body.document.get("schema") == 2
    assert body.source is not None
    try:
        raw = yaml.safe_load(body.source)
    except yaml.YAMLError as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=f"not valid YAML: {e}")]) from e
    return isinstance(raw, dict) and raw.get("schema") == 2


def _parse_v2_input(body: schemas.DesignInput) -> Design2:
    """Parse and validate an ADR 0018 (design2) input from YAML or a JSON document."""
    folder = _design2_folder()
    if body.source is not None:
        return parse_design2(body.source, folder=folder)
    assert body.document is not None
    data = worked_in(body.document, folder)
    design = Design2.model_validate(data).read_from(folder)
    if folder is not None and link(body.document) is not None:
        design.owning(own_paths(body.document, data))
    return design


def _validate_v2_design(body: schemas.DesignInput) -> tuple[Design2, KilnSpec]:
    """Validate an ADR 0018 design input and resolve its ``KilnSpec``."""
    try:
        design = _parse_v2_input(body)
        spec = from_design(design)
    except yaml.YAMLError as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=f"not valid YAML: {e}")]) from e
    except ValidationError as e:
        problems = [schemas.Problem(loc=list(p["loc"]), msg=p["msg"]) for p in e.errors()]
        raise InvalidDesignError(problems) from e
    except ValueError as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=str(e))]) from e
    return design, spec


def read_v2_design(body: schemas.V2DesignInput) -> KilnSpec:
    """Validate an ADR 0018 (design2) design from YAML or JSON and resolve its ``KilnSpec``."""
    return _validate_v2_design(body)[1]


def read_any_design(body: schemas.DesignInput) -> tuple[int, str, dict[str, Any], str, str]:
    """Validate a schema 1 or schema 2 design, returning
    ``(schema_version, name, document, source, build_key)``."""
    if _is_v2_input(body):
        design, _ = _validate_v2_design(body)
        document = design.model_dump(
            mode="json", by_alias=True, exclude_none=True, exclude_unset=True
        )
        source = (
            body.source if body.source is not None else yaml.safe_dump(document, sort_keys=False)
        )
        return 2, design.name, document, source, v2_build_key(source)
    kiln, source = read_design(body)
    return kiln.schema_version, kiln.name, design_document(kiln), source, build_key(kiln)


@router.get("/v2/examples")
async def list_v2_examples() -> list[schemas.V2ExampleSummary]:
    """List reference kiln IDs and names in ``examples/design2/``."""
    return await anyio.to_thread.run_sync(_list_v2_examples, _design2_dir())


@router.get("/v2/examples/{example_id}")
async def get_v2_example(example_id: str) -> schemas.V2ExampleDetail:
    """Return the YAML source of a reference kiln in ``examples/design2/``."""
    detail = await anyio.to_thread.run_sync(_get_v2_example, _design2_dir(), example_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such reference kiln")
    return detail


@router.get("/v2/templates")
async def list_v2_templates() -> list[schemas.V2ExampleSummary]:
    """List user-mode starter template IDs and names in ``examples/design2/``."""
    return await anyio.to_thread.run_sync(_list_v2_templates, _design2_dir())


@router.get("/v2/templates/{template_id}")
async def get_v2_template(template_id: str) -> schemas.V2ExampleDetail:
    """Return the YAML source of a user-mode starter template in ``examples/design2/``."""
    detail = await anyio.to_thread.run_sync(_get_v2_template, _design2_dir(), template_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such template")
    return detail


@router.post("/v2/check")
async def check_v2_design(body: schemas.V2DesignInput) -> schemas.V2CheckResponse:
    """Validate an ADR 0018 (design2) design and return its resolved summary."""
    spec = read_v2_design(body)
    return schemas.V2CheckResponse(
        id=spec.id,
        name=spec.name,
        chambers=[c.name for c in spec.chambers],
        roofs=[r.name for r in spec.roofs],
        fuels=[f.name for f in spec.fuels],
        missing=[schemas.V2MissingField(path=m.path, reason=m.reason) for m in spec.missing],
    )


@router.post("/v2/design")
async def design_v2(body: schemas.V2DesignRequest) -> dict[str, Any]:
    """Validate an ADR 0018 (design2) design and run engine v2 statics and heat."""
    spec = read_v2_design(body)

    def _run() -> dict[str, Any]:
        try:
            report = design_spec(
                spec,
                run_firing=body.run_firing,
                firing_limit_s=body.firing_limit_s,
            )
        except NotModelledError as e:
            raise InvalidDesignError([schemas.Problem(loc=[], msg=str(e))]) from e
        return report.to_dict()

    return await anyio.to_thread.run_sync(_run)
