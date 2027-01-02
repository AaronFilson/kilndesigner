"""What the API accepts and returns. The OpenAPI document and the web client come from here."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from kilndesigner.sheet import Check as V2CheckSheet
from kilndesigner_api.db import BuildStatus


class DesignInput(BaseModel):
    """A design to save: as YAML (the file, or the YAML tab) or as a JSON document (the forms)."""

    source: str | None = Field(default=None, max_length=262_144)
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


class LibraryMixPart(BaseModel):
    ingredient: str
    mass_kg: float
    density_kg_m3: float | None = None


class LibraryStudioRecipe(BaseModel):
    id: str
    name: str
    parts: list[LibraryMixPart]
    water_kg: float
    foam_pct: float = 0.0
    source: str | None = None


class Library(BaseModel):
    """What a design can choose from: materials, element alloys, cones, burners and what a
    castable can be mixed from."""

    materials: list[LibraryMaterial]
    ingredients: list[LibraryIngredient]
    alloys: list[LibraryEntry]
    cones: list[str]
    cone_rates: dict[str, list[int]]
    burners: list[LibraryEntry]
    studio_recipes: list[LibraryStudioRecipe] = Field(default_factory=list)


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

    resolve: bool = False


class V2DesignRequest(V2DesignInput):
    """Request body for ``POST /api/v2/design`` with optional transient firing controls."""

    run_firing: bool = False
    firing_limit_s: float | None = Field(default=None, gt=0, le=172_800.0)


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
    wall_front_m: float | None = None
    wall_back_m: float | None = None
    wall_left_m: float | None = None
    wall_right_m: float | None = None
    floor_thickness_m: float | None = None
    floor_profile: list[list[float]] | None = None
    spandrel_top_z: float | None = None
    within: list[str] | None = None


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
    spans: str | None = None
    transverse_intrados: list[list[float]] = Field(default_factory=list)
    transverse_extrados: list[list[float]] = Field(default_factory=list)
    x_crown: float | None = None
    cover_share: float | None = None


class Wall2D(BaseModel):
    """Standalone partition or end masonry wall."""

    name: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_foot: float
    z_top: float
    runs: str | None = None
    between: list[str] | None = None
    layers: list[WallLayer2D] | None = None
    chosen: bool | None = None


class Substructure2D(BaseModel):
    """Ground hillside bank, hearth floor slab, pedestal, pier, or kiln car substructure."""

    name: str
    kind: Literal["hillside", "floor", "pedestal", "pier", "car-deck", "car-frame", "rail"]
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float
    polygon_xz: list[list[float]] | None = None
    material: str | None = None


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
    plan: str | None = None
    lies: str | None = None
    wall_thickness_m: float | None = None
    wall_z_top: float | None = None
    grate_z: float | None = None
    polygon: list[list[float]] | None = None
    floor_profile: list[list[float]] | None = None
    roof_intrados: list[list[float]] | None = None
    roof_extrados: list[list[float]] | None = None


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
    top_width_m: float | None = None
    top_depth_m: float | None = None
    top_diameter_m: float | None = None
    wall_thickness_m: float | None = None
    stands: str | None = None
    flue_count: int | None = None
    has_cap: bool | None = None


class Opening2D(BaseModel):
    """Resolved 2D/3D placement summary for a door, stoke hole, burner port, or air inlet."""

    name: str
    kind: str
    on_part: str | None = None
    face: str | None = None
    x_centre: float | None = None
    y_centre: float | None = None
    z_foot: float | None = None
    z_top: float | None = None
    width_m: float | None = None
    height_m: float | None = None
    diameter_m: float | None = None
    wall_thickness_m: float | None = None
    shape: str | None = None
    in_section: bool | None = None


class Flue2D(BaseModel):
    """Resolved 2D/3D placement summary for a flue or inter-chamber passage."""

    name: str
    form: str | None = None
    x_min: float | None = None
    x_max: float | None = None
    y_min: float | None = None
    y_max: float | None = None
    z_floor: float | None = None
    z_top: float | None = None
    width_m: float | None = None
    height_m: float | None = None


class Setting2D(BaseModel):
    """Resolved 3D bounding box for a chamber's stacked ware and shelves."""

    chamber: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_foot: float
    z_top: float
    shelf_layers: int


class DimensionCallout2D(BaseModel):
    """A labeled SI-meter dimension callout for plan or section views."""

    label: str
    value_m: float
    view: Literal["plan", "section"]
    chosen: bool | None = None
    x0: float | None = None
    x1: float | None = None
    y0: float | None = None
    y1: float | None = None
    axis: Literal["h", "v"] | None = None


class FrontSectionBounds2D(BaseModel):
    """2D y-z front cross-section bounding box in SI meters."""

    min_y: float
    max_y: float
    min_z: float
    max_z: float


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


class V2DryoutSchedule(BaseModel):
    """HWI UR-14 first-firing dry-out and burnout schedule for one castable layer."""

    thickness_m: float
    ramp_c_per_hr: float
    steam_hold_c: float
    steam_hold_hours: float
    dehydration_hold_c: float
    dehydration_hold_hours: float
    high_temp_hold_c: float
    high_temp_hold_hours: float
    burnout_hold_c: float | None = None
    burnout_hold_hours: float = 0.0
    total_hours_to_600c: float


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
    dryout_schedule: V2DryoutSchedule | None = None


class V2BomRequest(V2DesignInput):
    """Request body for ``POST /api/v2/bom`` with optional OpenCascade CAD overlay."""

    include_cad: bool = False


class V2CadMasonrySummary(BaseModel):
    """Masonry part breakdown derived from an OpenCascade ``schema: 3`` solid."""

    whole_bricks: int
    cut_bricks: int
    special_bricks: int
    castable_parts: int
    gaskets: int
    total_masonry_parts: int
    counts_by_kind: dict[str, int]


class V2CadSteelCutItem(BaseModel):
    """One grouped steel member entry from a resolved fabrication cut list."""

    role: str
    section: str
    count: int
    length_m: float
    mass_kg: float


class V2CadDoorHardwareItem(BaseModel):
    """One quantified door weight, closure, or clearance entry from ``door_check``."""

    label: str
    quantity: float
    unit: str
    note: str


class V2CadPlumbingItem(BaseModel):
    """One component row from a resolved burner plumbing train BOM."""

    label: str
    quantity: float
    unit: str
    spec: str


class V2AnalyticalVsCadDelta(BaseModel):
    """Comparison of analytical ``V2Bom`` estimates against exact OpenCascade CAD totals."""

    analytical_bricks: int
    cad_brick_parts: int
    brick_ratio: float | None = None
    analytical_volume_m3: float
    cad_volume_m3: float
    volume_ratio: float | None = None


class V2ExactCadBomOverlay(BaseModel):
    """Exact CAD BOM overlay combining masonry, ironwork, door, plumbing, and delta data."""

    model_id: str | None = None
    kind: str
    part_count: int
    total_volume_m3: float
    masonry: V2CadMasonrySummary
    steel_cut_list: list[V2CadSteelCutItem]
    door_hardware: list[V2CadDoorHardwareItem]
    plumbing_train: list[V2CadPlumbingItem]
    delta: V2AnalyticalVsCadDelta | None = None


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
    exact_cad_bom: V2ExactCadBomOverlay | None = None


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
    """Principled ADR 0017 engineering check findings and ADR 0013 evaluable sheets."""

    id: str
    name: str
    findings: list[V2CheckFinding]
    sheets: list[V2CheckSheet] = Field(default_factory=list)


class V2HardwareRequest(V2DesignInput):
    """Request body for ``POST /api/v2/hardware`` with optional supply assumptions."""

    ambient_temp_f: float = 40.0
    voltage_v: float = Field(default=240.0, gt=0)
    phases: Literal[1, 3] = 1


class V2SteelBandSizing(BaseModel):
    """Circular tension band recommendation for round or domed kilns."""

    count: int
    width_mm: float
    thickness_mm: float
    tension_n: float
    section: str


class V2SteelSizing(BaseModel):
    """Structural steel restraint sizing (buckstays, tie-rods, or circular steel bands)."""

    restraint_kind: str
    thrust_n_per_m: float
    buckstay_section: str | None = None
    buckstay_count: int
    buckstay_spacing_m: float | None = None
    tie_rod_diameter_mm: float | None = None
    tie_rod_nominal: str | None = None
    tie_rod_tension_n: float
    tie_rod_count: int
    bands: V2SteelBandSizing | None = None
    allowable_stress_mpa: float
    notes: list[str]


class V2ElectricSizing(BaseModel):
    """Resistance element wire and NEC 125% branch-circuit sizing for electric kilns."""

    power_w: float
    voltage_v: float
    phases: int
    alloy_id: str
    wire_diameter_mm: float
    awg: int
    surface_load_w_cm2: float
    element_count: int
    element_resistance_ohm: float
    wire_length_m: float
    line_current_a: float
    required_ampacity_a: float
    breaker_amps: int
    supply_awg: str
    notes: list[str]


class V2GasSupplySizing(BaseModel):
    """Gas burner input and propane cylinder / ASME tank supply sizing."""

    fuel_kind: str
    burner_model: str | None = None
    burner_type: str
    burner_count: int
    rated_btu_hr_each: float
    total_btu_hr: float
    manifold_pressure_psi: float | None = None
    manifold_pressure_in_wc: float | None = None
    ambient_temp_f: float
    cylinder_capacity_btu_hr: float | None = None
    cylinders_100lb: int | None = None
    recommended_tank_gallons: int | None = None
    tank_capacity_btu_hr: float | None = None
    notes: list[str]


class V2HardwareResponse(BaseModel):
    """Aggregated structural steel, electrical, and gas supply sizing for a schema-2 kiln."""

    id: str
    name: str
    firing_kind: str
    steel: V2SteelSizing | None = None
    electric: V2ElectricSizing | None = None
    gas: V2GasSupplySizing | None = None
    notes: list[str]


class V2DxfRequest(V2DesignInput):
    """Request body for ``POST /api/v2/plan/dxf``."""

    units: Literal["metric", "imperial"] = "metric"


class V2BuilderMixIngredient(BaseModel):
    """One batched ingredient inside a castable mix in the schema-2 form builder."""

    ingredient: str
    mass_kg: float = Field(gt=0)
    density_kg_m3: float | None = None
    price_usd_per_kg: float | None = None


class V2BuilderMix(BaseModel):
    """One castable mix definition carried by the schema-2 form builder."""

    name: str
    ingredients: list[V2BuilderMixIngredient] = Field(default_factory=list)
    water_kg: float = Field(gt=0)
    foam_pct: float = 0.0
    measured_fired_density_kg_m3: float | None = None
    measured_shrinkage_pct: float | None = None
    measured_fired_to_c: float | None = None


class V2BuilderWallLayer(BaseModel):
    """One lining layer in the structured schema-2 form builder (hot face first)."""

    material: str
    thickness_m: float = Field(gt=0)
    role: str | None = None
    library: str | None = None
    mix: str | None = None
    construction: str | None = None


class V2BuilderDraft(BaseModel):
    """Structured form-builder representation for an ADR 0018 (schema: 2) kiln."""

    id: str = "builder-kiln"
    name: str = "Untitled Kiln"
    preset: str = "sprung_arch"
    shape: Literal["rectangle", "circle", "polygon", "oval", "outline"] = "rectangle"
    mode: Literal["user", "reference"] = "user"
    units: Literal["us", "metric"] = "metric"
    length_unit: Literal["m", "in", "ft"] | None = None
    notes: str = ""
    follows: str | None = None
    length_m: float | None = 0.9
    width_m: float | None = 0.7
    diameter_m: float | None = None
    sides: int | None = None
    height_m: float | None = 0.9
    roof_form: Literal["vault", "dome", "flat", "open"] = "vault"
    roof_profile: str | None = "circular-segment"
    roof_spans: Literal["across", "along"] | None = "across"
    arch_rise_m: float | None = None
    crown_height_m: float | None = None
    is_car_kiln: bool = False
    wall_layers: list[V2BuilderWallLayer] = Field(default_factory=list)
    crown_layers: list[V2BuilderWallLayer] = Field(default_factory=list)
    floor_layers: list[V2BuilderWallLayer] = Field(default_factory=list)
    mixes: dict[str, V2BuilderMix] = Field(default_factory=dict)
    heating_kind: Literal["gas", "electric", "wood", "oil", "hybrid", "solid", "none"] = "gas"
    fuel_kind: str | None = "propane"
    burner_type: str | None = "venturi"
    burner_model: str | None = None
    burner_count: int | None = None
    burner_rating_w: float | None = None
    burner_pressure_pa: float | None = None
    element_alloy: str | None = None
    element_power_w: float | None = None
    element_voltage_v: float | None = None
    element_current_a: float | None = None
    element_breaker_a: float | None = None
    element_count: int | None = None
    element_faces: list[str] = Field(default_factory=list)
    chimney_height_m: float | None = None
    chimney_width_m: float | None = None
    chimney_depth_m: float | None = None
    chimney_diameter_m: float | None = None
    chimney_shape: Literal["rectangle", "circle"] | None = None
    flue_width_m: float | None = None
    flue_height_m: float | None = None
    flue_area_m2: float | None = None
    draft_kind: str = "down"
    target_cone: str | None = "10"
    target_temp_c: float | None = None
    target_rate_c_per_hr: int = 60
    firing_time_hr: float | None = None
    atmosphere: str | None = "oxidation"
    restraint_by: str | None = None
    shell_finish: str | None = None
    ambient_temp_c: float | None = None
    elevation_m: float | None = None
    door_width_m: float | None = None
    door_height_m: float | None = None
    bag_wall_height_m: float | None = None
    bag_wall_thickness_m: float | None = None
    firebox_width_m: float | None = None
    firebox_length_m: float | None = None


class V2BuilderRenderResponse(BaseModel):
    """Rendered schema: 2 YAML source from a structured builder draft."""

    source: str


class V2ArchBrickSchedule(BaseModel):
    """Arch brick taper combination schedule for one vaulted roof."""

    name: str
    profile: str | None = None
    span_m: float
    rise_m: float
    thickness_m: float
    inside_radius_m: float
    central_angle_deg: float
    skewback_angle_deg: float
    arch_length_m: float
    bricks_per_ring: dict[str, int]
    total_per_ring: int
    ring_count: int
    total_bricks: int
    source_table: str


class V2RingBrickSchedule(BaseModel):
    """Circular wall brick combination schedule for one cylindrical lining."""

    name: str
    inside_diameter_m: float
    thickness_m: float
    counts_per_course: dict[str, int]
    total_per_course: int
    courses: int
    total_bricks: int
    source_table: str


class V2CourseLayout(BaseModel):
    """Course-by-course masonry layout for one chamber wall, partition, or bag wall."""

    part: str
    width_or_circumference_m: float
    height_m: float
    brick_length_m: float
    course_height_m: float
    courses: int
    bricks_per_course: int
    bond: str
    total_bricks: int


class V2MortarEstimate(BaseModel):
    """BNZ refractory mortar estimate for brick masonry."""

    brick_count: int
    mortar_kg_lo: float
    mortar_kg_hi: float
    bags_25kg_lo: int
    bags_25kg_hi: int
    reference: str


class V2BrickScheduleResponse(BaseModel):
    """Complete shop-floor masonry brick, arch taper, and mortar schedule."""

    id: str
    name: str
    arches: list[V2ArchBrickSchedule]
    rings: list[V2RingBrickSchedule]
    courses: list[V2CourseLayout]
    mortar: V2MortarEstimate
    notes: list[str]


class V2ScheduleSegment(BaseModel):
    """One firing schedule step (ramp, hold, or controlled cool)."""

    label: str
    target_temp_c: float
    rate_c_per_hr: float | None = None
    duration_hr: float | None = None
    hold_hr: float = 0.0
    segment_type: Literal["ramp", "hold", "cool"] = "ramp"


class V2SchedulePreset(BaseModel):
    """Named preset firing schedule definition."""

    id: str
    name: str
    segments: list[V2ScheduleSegment]


class V2SchedulePoint(BaseModel):
    """One timestamped point along an evaluated firing curve."""

    time_hr: float
    temp_c: float
    segment_index: float


class V2FiringSchedule(BaseModel):
    """Evaluated firing curve, Orton cone equivalence, and controller program."""

    name: str
    peak_temp_c: float
    total_duration_hr: float
    estimated_cone: str | None = None
    points: list[V2SchedulePoint]
    controller_program: str
    notes: list[str]


class V2FurnitureLayout(BaseModel):
    """Kiln shelf/post furniture count, stacking volume, and thermal load."""

    shelves_per_layer: int
    shelf_layers: int
    total_shelves: int
    post_count: int
    shelf_width_m: float
    shelf_depth_m: float
    stacking_volume_m3: float
    furniture_mass_kg: float
    ware_mass_kg: float
    total_thermal_load_kg: float
    notes: list[str]


class V2ScheduleRequest(BaseModel):
    """Request body for ``POST /api/v2/schedule``."""

    preset: str | None = None
    name: str | None = None
    ambient_c: float = 20.0
    segments: list[V2ScheduleSegment] | None = Field(default=None, max_length=64)
    source: str | None = Field(default=None, max_length=262_144)
    document: dict[str, Any] | None = None
    resolve: bool = False
    shelf_clearance_m: float = Field(default=0.22, gt=0)
    ware_density_kg_m3: float = Field(default=320.0, ge=0)

    @model_validator(mode="after")
    def _validate_design_pair(self) -> Self:
        if self.source is not None and self.document is not None:
            raise ValueError("send at most one of `source` or `document`, not both")
        return self


class V2ScheduleResponse(BaseModel):
    """Evaluated firing schedule and optional KilnSpec shelf/furniture layout."""

    schedule: V2FiringSchedule
    furniture: V2FurnitureLayout | None = None


class V2FoundationAnalysis(BaseModel):
    """Foundation bearing and concrete-slab thermal spalling summary."""

    id: str
    name: str
    floor_below: str | None = None
    is_concrete_slab: bool
    footprint_m2: float | None = None
    estimated_dead_load_kg: float | None = None
    bearing_pressure_kpa: float | None = None
    underside_temp_c: float | None = None
    concrete_cp_j_kg_k: float | None = None
    moisture_pct: float
    air_gap_recommended: bool
    spalling_risk: Literal["none", "caution", "high", "not_applicable"]
    missing: list[V2MissingField]
    notes: list[str]


class V2DoorHeaderItem(BaseModel):
    """BIA TN 31B / AISC 360-16 lintel analysis for one door opening."""

    name: str
    host: str | None = None
    face: str | None = None
    shape: str | None = None
    clear_span_m: float | None = None
    bearing_m: float | None = None
    effective_span_m: float | None = None
    wall_thickness_m: float | None = None
    wall_above_m: float | None = None
    arching_applies: bool | None = None
    load_model: Literal["arching_triangle", "full_wall", "unmodelled"]
    total_load_n: float | None = None
    max_moment_nm: float | None = None
    required_sx_in3: float | None = None
    recommended_section: str | None = None
    notes: list[str]


class V2DoorHeaderAnalysis(BaseModel):
    """Aggregated door header analysis across door openings in a KilnSpec."""

    id: str
    name: str
    doors: list[V2DoorHeaderItem]
    missing: list[V2MissingField]
    notes: list[str]


class V2HybridFiringAnalysis(BaseModel):
    """Hybrid electric + combustion firing heat-share and handover analysis."""

    id: str
    name: str
    alloy_id: str
    alloy_name: str
    endothermic_limit_c: float
    handover_temp_c: float
    electric_kw: float | None = None
    burner_btu_hr: float | None = None
    burner_kw: float | None = None
    total_peak_input_kw: float | None = None
    electric_peak_share: float | None = None
    late_available_heat_fraction: float | None = None
    late_burner_delivered_kw: float | None = None
    late_electric_share: float | None = None
    target_temp_c: float | None = None
    fuel_kinds: list[str]
    missing: list[V2MissingField]
    notes: list[str]


class V2EngineeringRequest(V2DesignInput):
    """Request body for ``POST /api/v2/engineering``."""

    moisture_pct: float = Field(default=3.0, ge=0.0, le=10.0)
    handover_temp_c: float = 900.0


class V2EngineeringResponse(BaseModel):
    """Combined foundation, door header, hybrid firing, and evaluable check sheets."""

    id: str
    name: str
    foundation: V2FoundationAnalysis
    door_headers: V2DoorHeaderAnalysis
    hybrid: V2HybridFiringAnalysis | None = None
    check_sheets: list[V2CheckSheet]


class UserOut(BaseModel):
    """Public profile returned for the signed-in user."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str
    created_at: datetime


class AuthSessionResponse(BaseModel):
    """Current authentication state plus instance flags for the frontend shell."""

    user: UserOut | None = None
    auth_required: bool = False
    site_label: str | None = None


class SignUpInput(BaseModel):
    """Account registration payload."""

    email: str = Field(max_length=320)
    password: str = Field(max_length=256)
    display_name: str | None = Field(default=None, max_length=120)


class V2ReferenceFact(BaseModel):
    """One printed or derived fact extracted from a reference kiln's primary source."""

    value: Any = None
    unit: str | None = None
    low: float | None = None
    high: float | None = None
    basis: str | None = None
    note: str | None = None


class V2ReferenceFactsResponse(BaseModel):
    """Primary-source citation, printed facts, and linked schema-3 CAD IDs for a reference kiln."""

    id: str
    citation: str
    facts: dict[str, V2ReferenceFact]
    resolved_cad_ids: list[str]


class V2SynthesizeRequest(BaseModel):
    """User engineering brief for synthesizing a reference-backed buildable kiln."""

    ware_volume_l: float = Field(gt=0, le=50_000)
    target_cone: str = "10"
    fuel_kind: Literal[
        "electric", "propane", "natural_gas", "wood", "oil", "hybrid_electric_gas"
    ] = "propane"
    draft_kind: Literal["none", "updraft", "downdraft", "crossdraft", "catenary"] = "downdraft"
    atmosphere: Literal["oxidation", "reduction", "salt_soda"] = "reduction"
    max_outer_width_m: float | None = Field(default=None, gt=0)
    target_firing_hours: float | None = Field(default=None, gt=0, le=336.0)
    roof_preference: Literal["auto", "vault", "catenary", "dome", "flat"] = "auto"
    name: str = "Synthesized Kiln"
    run_firing: bool = True


class V2ReferencePrecedent(BaseModel):
    """One reference-kiln precedent surfaced during parametric synthesis."""

    kiln_id: str
    name: str
    similarity_score: float
    shared_traits: list[str]
    volume_m3: float | None = None
    fuel_kind: str
    draft_kind: str
    citation: str


class V2DesignRationaleItem(BaseModel):
    """One documented sizing/material choice during kiln synthesis."""

    parameter: str
    value: Any = None
    reason: str


class V2SynthesizeResponse(BaseModel):
    """Synthesized schema-2 YAML, validated V2Report, nearest precedents, and firing summary."""

    name: str
    yaml_text: str
    report: dict[str, Any]
    precedents: list[V2ReferencePrecedent]
    design_rationale: list[V2DesignRationaleItem]
    firing_summary: dict[str, Any] | None = None


class V2ResolvedSummary(BaseModel):
    """Metadata summary for one ``schema: 3`` OpenCascade brick-by-brick CAD kiln."""

    id: str
    name: str
    kind: str
    design2_id: str | None = None
    source_count: int
    figure_count: int = 0
    value_count: int


class V2ResolvedValueEntry(BaseModel):
    """One sourced or explicitly chosen value from a ``schema: 3`` resolved CAD kiln."""

    path: str
    value: str
    source: str | None = None
    choice: str | None = None
    status: str | None = None
    band: list[str] | None = None
    courses: int | None = None
    question: str | None = None


class V2ResolvedDetailResponse(BaseModel):
    """Full values ledger, B-rep solid summary, and engineering check report."""

    id: str
    name: str
    kind: str
    design2_id: str | None = None
    part_count: int
    total_volume_m3: float
    counts_by_kind: dict[str, int]
    volumes_by_kind_m3: dict[str, float]
    values: list[V2ResolvedValueEntry]
    figures: dict[str, Any] = Field(default_factory=dict)
    questions: dict[str, Any] = Field(default_factory=dict)
    unmodeled: list[dict[str, Any]] = Field(default_factory=list)
    report: dict[str, Any]
    report_markdown: str
    source: str


class V2ResolvedPartMesh(BaseModel):
    """Tessellated B-rep geometry for one brick, post, slab, or steel hardware part."""

    name: str
    kind: str
    material: str | None = None
    positions: list[float]
    indices: list[int]


class V2ResolvedBounds3D(BaseModel):
    """3D bounding box (min/max XYZ in SI meters) for a tessellated resolved CAD model."""

    min: list[float]
    max: list[float]


class V2ResolvedArticulation(BaseModel):
    """Door/car articulation transform applied when inspecting an opened kiln in 3D."""

    mode: Literal["hinge", "translate"]
    target: Literal["door", "plug"]
    name_prefix: str | None = None
    kind: str | None = None
    pivot: list[float] | None = None
    axis: list[float] | None = None
    angle_deg: float | None = None
    offset: list[float] | None = None


class V2ResolvedMeshResponse(BaseModel):
    """Full tessellated OpenCascade solid assembly ready for 3D WebGL/SVG rendering."""

    id: str
    name: str
    units: Literal["m"] = "m"
    part_count: int
    bounds: V2ResolvedBounds3D
    parts: list[V2ResolvedPartMesh]
    articulations: list[V2ResolvedArticulation] = Field(default_factory=list)


class V2SynthesizeResolvedResponse(BaseModel):
    """Synthesized ``schema: 3`` brick-by-brick CAD kiln, 3D mesh, SVG cut-sheet, and report."""

    name: str
    kind: Literal[
        "box-electric",
        "round-electric",
        "catenary",
        "groundhog",
        "crossdraft",
        "updraft-box",
        "updraft-car",
        "box-gas",
        "downdraft-fuel",
    ]
    yaml_text: str
    part_count: int
    total_volume_m3: float
    counts_by_kind: dict[str, int]
    volumes_by_kind_m3: dict[str, float]
    values: list[V2ResolvedValueEntry]
    report: dict[str, Any]
    report_markdown: str
    mesh: V2ResolvedMeshResponse
    sheet_svg: str
    precedents: list[V2ReferencePrecedent]
    design_rationale: list[V2DesignRationaleItem]


class V2ResolvedBomRow(BaseModel):
    """Material-grouped OpenCascade CAD solid BOM row."""

    kind: str
    material: str
    part_count: int
    volume_m3: float
    mass_kg: float | None = None


class V2ResolvedBomTotals(BaseModel):
    """Aggregate part counts, volume, and mass across a resolved CAD kiln."""

    part_count: int
    masonry_parts: int
    steel_parts: int
    plumbing_parts: int
    total_volume_m3: float
    estimated_mass_kg: float | None = None


class V2ResolvedBomResponse(BaseModel):
    """Exact CAD part BOM for a ``schema: 3`` kiln."""

    id: str | None = None
    name: str
    kind: str
    rows: list[V2ResolvedBomRow]
    totals: V2ResolvedBomTotals


class V2ResolvedCadRequest(V2DesignInput):
    """Request to build a ``schema: 3`` OpenCascade brick-by-brick CAD model from ``schema: 2``."""

    tolerance_mm: float = Field(default=4.0, ge=2.0, le=20.0)


class V2ResolvedCadResponse(BaseModel):
    """Full ``schema: 3`` brick-by-brick CAD mesh, SVG blueprint, BOM, and snapping notes."""

    name: str
    kind: Literal[
        "box-electric",
        "round-electric",
        "catenary",
        "groundhog",
        "crossdraft",
        "updraft-box",
        "updraft-car",
        "box-gas",
        "downdraft-fuel",
    ]
    yaml_text: str
    part_count: int
    total_volume_m3: float
    counts_by_kind: dict[str, int]
    volumes_by_kind_m3: dict[str, float]
    mesh: V2ResolvedMeshResponse
    sheet_svg: str
    bom: V2ResolvedBomResponse
    report_markdown: str
    snapping_notes: list[V2DesignRationaleItem]


class SignInInput(BaseModel):
    """Email + password sign-in payload."""

    email: str = Field(max_length=320)
    password: str = Field(max_length=256)


class ChangePasswordInput(BaseModel):
    """Authenticated password change payload."""

    current_password: str = Field(max_length=256)
    new_password: str = Field(max_length=256)


class DeleteAccountInput(BaseModel):
    """Password-confirmed account deletion payload."""

    password: str = Field(max_length=256)


class V2FiringLogTracePoint(BaseModel):
    """One downsampled controller firing-log comparison point."""

    time_hr: float
    measured_c: float
    predicted_c: float
    calibrated_c: float


class V2FiringLogCompareRequest(V2DesignInput):
    """Request payload for ``POST /api/v2/firing-log/compare``."""

    log_text: str = Field(min_length=1, max_length=2_000_000)
    format_hint: Literal[
        "auto",
        "kiln_controller_json",
        "kiln_controller_csv",
        "bartlett_genesis_csv",
        "kilnlink_csv",
    ] = "auto"
    calibrate: bool = True


class V2FiringLogComparisonResponse(BaseModel):
    """Measured vs baseline/calibrated Engine v2 transient firing-log comparison."""

    format_name: str
    point_count: int
    duration_hours: float
    rmse_k: float
    rmse_f: float
    max_abs_error_k: float
    measured_peak_c: float
    predicted_peak_c: float
    ramp_rate_mae_c_hr: float
    calibrated: bool
    conductivity_scale: float
    loss_scale: float
    calibrated_rmse_k: float
    calibrated_rmse_f: float
    warnings: list[str]
    trace: list[V2FiringLogTracePoint]
    steps: list[dict[str, Any]]
