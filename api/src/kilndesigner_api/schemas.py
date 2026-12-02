"""What the API accepts and returns. The OpenAPI document and the web client come from here."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from kilndesigner_api.db import BuildStatus


class DesignInput(BaseModel):
    """A design to save: as YAML (the file, or the YAML tab) or as a JSON document (the forms)."""

    source: str | None = None
    document: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.source is None) == (self.document is None):
            raise ValueError("send either `source` (YAML) or `document` (JSON), not both")
        return self


class Problem(BaseModel):
    """One reason a design is not valid, with where it is in the document."""

    loc: list[str | int]
    msg: str


class InvalidDesign(BaseModel):
    detail: list[Problem]


class VersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    build_key: str
    created_at: datetime


class Version(VersionSummary):
    schema_version: int
    document: dict[str, Any]
    source: str


class DesignSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_at: datetime
    updated_at: datetime


class Design(DesignSummary):
    versions: list[VersionSummary]
    latest: Version


class Build(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    status: BuildStatus
    files: list[str]
    notes: list[str]
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class Simulation(BaseModel):
    """A simulated firing's status. When done, its results are under /simulations/{key}/…"""

    model_config = ConfigDict(from_attributes=True)

    key: str
    status: BuildStatus
    summary: dict[str, Any] | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class CheckedDesign(BaseModel):
    """A valid design, both ways: the JSON document the forms edit and the YAML the tab shows."""

    document: dict[str, Any]
    source: str


class LibraryMaterial(BaseModel):
    id: str
    name: str
    kind: str
    max_service: str | None
    density: str


class LibraryEntry(BaseModel):
    id: str
    name: str


class LibraryIngredient(BaseModel):
    id: str
    name: str
    role: str
    needs_density: bool  # no sourced density: the mix must give one


class Library(BaseModel):
    """What a design can choose from: materials, element alloys, cones, burners and what a
    castable can be mixed from."""

    materials: list[LibraryMaterial]
    ingredients: list[LibraryIngredient]
    alloys: list[LibraryEntry]
    cones: list[str]
    cone_rates: dict[str, list[int]]
    burners: list[LibraryEntry]


class V2ExampleSummary(BaseModel):
    """A reference kiln example in ``examples/design2/``."""

    id: str
    name: str


class V2ExampleDetail(V2ExampleSummary):
    """A reference kiln example in ``examples/design2/`` with its YAML source."""

    source: str


class V2MissingField(BaseModel):
    """A design path whose value is absent or unmodelled."""

    path: str
    reason: str


class V2DesignInput(DesignInput):
    """An ADR 0018 (design2) design: as YAML (``source``) or a JSON ``document``."""


class V2DesignRequest(V2DesignInput):
    """Request body for ``POST /api/v2/design`` with optional transient firing controls."""

    run_firing: bool = False
    firing_limit_s: float | None = Field(default=None, gt=0)


class V2CheckResponse(BaseModel):
    """Resolved summary of a valid ADR 0018 (design2) design."""

    id: str
    name: str
    mode: str = "user"
    target_cone: str | None = None
    chambers: list[str]
    roofs: list[str]
    fuels: list[str]
    missing: list[V2MissingField]


class V2CatalogEntry(BaseModel):
    """Summary metadata for a design in ``examples/design2/`` (reference, template, or user)."""

    id: str
    name: str
    category: Literal["reference", "template", "user"]
    fuels: list[str]
    roof_forms: list[str]
    chamber_count: int
    target_cone: str | None = None


class V2CatalogDetail(V2CatalogEntry):
    """Full catalog entry with YAML source for a design in ``examples/design2/``."""

    source: str


class GeometryBounds2D(BaseModel):
    """2D x-y bounding box in SI meters."""

    min_x: float
    max_x: float
    min_y: float
    max_y: float


class SectionBounds2D(BaseModel):
    """2D x-z cross-section bounding box in SI meters."""

    min_x: float
    max_x: float
    min_z: float
    max_z: float


class WallLayer2D(BaseModel):
    """One lining layer in a chamber wall or roof section."""

    material: str
    role: str | None = None
    thickness_m: float


class PlanChamber2D(BaseModel):
    """Resolved 2D plan footprint and elevation summary for one chamber."""

    name: str
    plan: str | None = None
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_floor: float
    z_top: float | None = None
    width_m: float | None = None
    length_m: float | None = None
    diameter_m: float | None = None
    sides: int | None = None
    polygon: list[list[float]]
    wall_layers: list[WallLayer2D]


class SectionRoof2D(BaseModel):
    """Resolved x-z cross-section intrados/extrados curves for one roof."""

    name: str
    form: str | None = None
    profile: str | None = None
    over: list[str]
    span_m: float | None = None
    rise_m: float | None = None
    z_springing: float | None = None
    z_crown: float | None = None
    thickness_m: float
    intrados: list[list[float]]
    extrados: list[list[float]]
    layers: list[WallLayer2D]


class Firebox2D(BaseModel):
    """Resolved 2D bounding box for a firebox."""

    name: str
    role: str | None = None
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_floor: float | None = None
    z_top: float | None = None


class BagWall2D(BaseModel):
    """Resolved 2D bounding box for a bag wall or baffle."""

    name: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_foot: float | None = None
    z_top: float | None = None
    thickness_m: float | None = None


class Chimney2D(BaseModel):
    """Resolved 2D plan and vertical extent for a chimney."""

    name: str
    shape: str | None = None
    x_centre: float | None = None
    y_centre: float | None = None
    width_m: float | None = None
    depth_m: float | None = None
    diameter_m: float | None = None
    z_foot: float | None = None
    z_top: float | None = None
    height_m: float | None = None


class DimensionCallout2D(BaseModel):
    """A labeled SI-meter dimension callout for plan or section views."""

    label: str
    value_m: float
    view: Literal["plan", "section"]


class V2GeometryPreview(BaseModel):
    """Pure-KilnSpec 2D plan (x-y) and cross-section (x-z) preview in SI meters."""

    id: str
    name: str
    units: Literal["m"] = "m"
    plan_bounds: GeometryBounds2D | None = None
    section_bounds: SectionBounds2D | None = None
    chambers: list[PlanChamber2D]
    roofs: list[SectionRoof2D]
    fireboxes: list[Firebox2D]
    bag_walls: list[BagWall2D]
    chimneys: list[Chimney2D]
    dimensions: list[DimensionCallout2D]
    missing: list[V2MissingField]


class V2BomItem(BaseModel):
    """One masonry, fibre, or castable layer in a pure-KilnSpec BOM."""

    part: str
    role: str | None = None
    material: str
    material_kind: str | None = None
    area_m2: float
    thickness_m: float
    volume_m3: float
    net_bricks: int
    bricks_with_waste: int
    courses: int | None = None
    fibre_rolls: int | None = None
    mass_kg: float | None = None


class V2BomMaterialTotal(BaseModel):
    """Aggregated material totals across all kiln parts."""

    material: str
    material_name: str | None = None
    material_kind: str | None = None
    area_m2: float
    volume_m3: float
    net_bricks: int
    bricks_with_waste: int
    mass_kg: float | None = None


class V2CastableItem(BaseModel):
    """Castable batch requirement for one placed refractory castable layer."""

    part: str
    material: str
    mix_name: str | None = None
    volume_m3: float
    dry_mass_kg: float
    bags_25kg: int
    water_liters_lo: float
    water_liters_hi: float
    ingredients: list[str]


class V2BomResponse(BaseModel):
    """Pure-KilnSpec Bill of Materials, Castable Batch Sheet, and provenance."""

    id: str
    name: str
    items: list[V2BomItem]
    totals_by_material: list[V2BomMaterialTotal]
    castables: list[V2CastableItem]
    total_bricks: int
    total_bricks_with_waste: int
    total_mass_kg: float
    total_volume_m3: float
    steps: list[dict[str, Any]]
    missing: list[V2MissingField]


class V2CheckFinding(BaseModel):
    """One principled engineering check finding layered atop a verified V2Report."""

    code: str
    severity: Literal["error", "warning", "info"]
    category: Literal["statics", "thermal", "materials", "geometry", "completeness"]
    title: str
    detail: str
    metric: str | None = None
    reference: str | None = None


class V2ChecksResponse(BaseModel):
    """Principled ADR 0017 engineering check findings for one schema-2 kiln."""

    id: str
    name: str
    findings: list[V2CheckFinding]
