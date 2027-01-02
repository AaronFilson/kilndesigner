"""V2-1 shared contract: read-only banded SI geometry and firing specs from ADR 0018 designs.

Replaces ``kilndesigner.model.Kiln`` at the ``v2`` boundary for ``v2/heat`` and ``v2/statics``
without importing ``model.py`` or altering solver physics. Unknowns (``not_given``, open
conflicts, and ``solve`` entries) stay recorded in ``KilnSpec.missing`` instead of forcing
unprinted point defaults, while known uncertainties remain `(lo, hi, nominal)` SI bands resolved
through ``kilndesigner.design2.derive.Resolver``.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from kilndesigner.design2 import load
from kilndesigner.design2.bands import Q, const
from kilndesigner.design2.derive import NotGivenError, OpenConflictError, Resolver
from kilndesigner.design2.design import Design
from kilndesigner.design2.firing import State, end_targets, zone_of
from kilndesigner.design2.frame import Axis, Offset
from kilndesigner.design2.parts import (
    ARCHED,
    BagWall,
    Between,
    Burners,
    Chamber,
    Chimney,
    ChimneySection,
    Damper,
    Elements,
    Evenly,
    Firebox,
    Flue,
    Fuel,
    Grid,
    Lining,
    Loop,
    Member,
    Moving,
    OilDrip,
    Opening,
    Pattern,
    Post,
    Restraint,
    Ring,
    Roof,
    RoofStation,
    Row,
    Segment,
    Shell,
    Springing,
    Stretch,
    Wall,
)
from kilndesigner.design2.reference import facts as _design2_facts
from kilndesigner.design2.values import Valued
from kilndesigner.units import Q_, si

DEFAULT_DESIGN2_DIR = Path(__file__).resolve().parents[4] / "examples" / "archive" / "design2"


@dataclass(frozen=True)
class Band:
    """An SI interval ``[lo, hi]`` with an optional nominal point value."""

    lo: float
    hi: float
    nominal: float | None = None

    def __post_init__(self) -> None:
        if math.isfinite(self.lo) and math.isfinite(self.hi) and self.lo > self.hi + 1e-12:
            raise ValueError(f"band lower bound {self.lo} exceeds upper bound {self.hi}")
        if self.lo > self.hi and not (math.isnan(self.lo) or math.isnan(self.hi)):
            raise ValueError(f"band lower bound {self.lo} exceeds upper bound {self.hi}")

    @property
    def exact(self) -> bool:
        return (
            math.isfinite(self.lo)
            and math.isfinite(self.hi)
            and math.isclose(self.lo, self.hi, rel_tol=1e-9, abs_tol=1e-12)
        )

    @property
    def mid(self) -> float:
        return 0.5 * (self.lo + self.hi)

    @property
    def point(self) -> float:
        return self.nominal if self.nominal is not None else self.mid


@dataclass(frozen=True)
class MissingField:
    """A design path whose numeric or symbolic value is absent or open in the design record."""

    path: str
    reason: str


@dataclass(frozen=True)
class LayerSpec:
    material: str
    library: str | None
    mix: str | None
    thickness: Band | None
    role: str | None
    bonded: bool | None
    construction: str | None = None


@dataclass(frozen=True)
class LiningSpec:
    name: str
    faces: tuple[str, ...]
    z_from: Band | None
    z_to: Band | None
    total_thickness: Band | None
    layers: tuple[LayerSpec, ...]
    backing_by: str | None
    backing_part: str | None

    @property
    def known_thickness(self) -> Band | None:
        """Total lining thickness if known, else the sum of layers with known thickness."""
        if self.total_thickness is not None:
            return self.total_thickness
        known = [layer.thickness for layer in self.layers if layer.thickness is not None]
        if not known:
            return None
        nom = (
            sum(b.nominal for b in known if b.nominal is not None)
            if all(b.nominal is not None for b in known)
            else None
        )
        return Band(lo=sum(b.lo for b in known), hi=sum(b.hi for b in known), nominal=nom)


@dataclass(frozen=True)
class StateSpec:
    stage: str | None
    hours: tuple[float, float] | None
    open_share: Band | None
    says: str | None


@dataclass(frozen=True)
class PlanStationSpec:
    name: str
    x: Band | None
    width: Band | None


@dataclass(frozen=True)
class FloorStretchSpec:
    name: str
    x_from: Band | None
    x_to: Band | None
    z: Band | None
    z_end: Band | None
    surface: str | None


@dataclass(frozen=True)
class OutlineSegmentSpec:
    name: str
    shape: str | None
    x_from: Band | None
    y_from: Band | None
    z_from: Band | None
    x_to: Band | None
    y_to: Band | None
    z_to: Band | None
    radius: Band | None
    bows: str | None


@dataclass(frozen=True)
class ChamberSpec:
    name: str
    plan: str | None
    length: Band | None
    width: Band | None
    diameter: Band | None
    sides: int | None
    x_from: Band | None
    x_centre: Band | None
    y_centre: Band | None
    z_floor: Band | None
    z_top: Band | None
    stations: tuple[PlanStationSpec, ...]
    floor_surface: str | None
    floor_thickness: Band | None
    floor_below: tuple[str, ...]
    walls: tuple[LiningSpec, ...]
    within: tuple[str, ...]
    holds: str | None
    volume: Band | None
    across: str | None = None
    outline: tuple[OutlineSegmentSpec, ...] = ()
    floor_stretches: tuple[FloorStretchSpec, ...] = ()
    floor_lining: LiningSpec | None = None
    written_length: Band | None = None
    written_width: Band | None = None
    written_diameter: Band | None = None


@dataclass(frozen=True)
class SpringingSpec:
    name: str
    face: str | None
    z: Band | None


@dataclass(frozen=True)
class RoofStationSpec:
    name: str
    x: Band | None
    profile: str | None
    springings: tuple[SpringingSpec, ...]
    rise: Band | None
    z_crown: Band | None
    span: Band | None
    curve: str | None
    radius: Band | None


@dataclass(frozen=True)
class RoofSpec:
    name: str
    over: tuple[str, ...]
    form: str | None
    floor_of: str | None
    profile: str | None
    spans: str | None
    springings: tuple[SpringingSpec, ...]
    rise: Band | None
    z_crown: Band | None
    x_crown: Band | None
    cover_thickness: Band | None
    cover_share: Band | None
    linings: tuple[LiningSpec, ...]
    crosses: str | None
    rise_from: str | None = None
    y_crown: Band | None = None
    stations: tuple[RoofStationSpec, ...] = ()


@dataclass(frozen=True)
class WallSpec:
    name: str
    between: tuple[str, ...]
    runs: str | None
    thickness: Band | None
    lining: LiningSpec
    x_face: Band | None = None
    y_face: Band | None = None
    x_from: Band | None = None
    x_to: Band | None = None
    y_from: Band | None = None
    y_to: Band | None = None
    z_foot: Band | None = None
    z_top: Band | None = None


@dataclass(frozen=True)
class FireboxSpec:
    name: str
    fires: tuple[str, ...]
    role: str | None
    lies: str | None
    within: str | None
    shares: tuple[str, ...]
    axis: str | None
    stoking_faces: tuple[str, ...]
    length: Band | None
    width: Band | None
    diameter: Band | None
    height: Band | None
    x_from: Band | None
    x_centre: Band | None
    y_centre: Band | None
    z_floor: Band | None
    z_top: Band | None
    grate_z: Band | None
    grate_area: Band | None
    bar_thickness: Band | None
    walls: tuple[LiningSpec, ...]
    plan: str | None = None
    floor_stretches: tuple[FloorStretchSpec, ...] = ()
    roof_form: str | None = None
    roof_z_springing: Band | None = None
    roof_rise: Band | None = None
    roof_z_crown: Band | None = None


@dataclass(frozen=True)
class PostSpec:
    name: str
    in_part: str | None
    x: Band | None
    y: Band | None
    width: Band | None
    depth: Band | None
    z_foot: Band | None
    z_top: Band | None
    material: str | None = None


@dataclass(frozen=True)
class MovingSpec:
    name: str
    form: str | None
    moves: tuple[str, ...]
    runs_on: str | None = None
    carriers: Band | None = None
    width: Band | None = None
    length: Band | None = None


@dataclass(frozen=True)
class PatternSpec:
    kind: str
    axis: str | None = None
    first: Band | None = None
    pitch: Band | None = None
    follows: str | None = None
    start: Band | None = None
    end: Band | None = None
    radius: Band | None = None
    radius_to: str | None = None
    x_centre: Band | None = None
    y_centre: Band | None = None
    phase: Band | None = None
    phase_face: str | None = None
    first_x: Band | None = None
    first_y: Band | None = None
    pitch_x: Band | None = None
    pitch_y: Band | None = None
    along_x: Band | None = None
    along_y: Band | None = None
    around: str | None = None
    inset: Band | None = None
    z: Band | None = None
    of: str | None = None


@dataclass(frozen=True)
class MemberSpec:
    n: int
    name: str | None
    at: tuple[str, ...]
    width: Band | None
    height: Band | None
    length: Band | None
    depth: Band | None
    diameter: Band | None
    x: Band | None
    y: Band | None
    z: Band | None
    bearing: Band | None
    states: tuple[StateSpec, ...]


@dataclass(frozen=True)
class OpeningSpec:
    name: str
    role: str | None
    also: tuple[str, ...]
    host: str | None
    face: str | None
    joins: tuple[str, ...]
    shape: str | None
    width: Band | None
    height: Band | None
    length: Band | None
    diameter: Band | None
    area: Band | None
    total_area: Band | None
    count: Band | None
    x: Band | None
    y: Band | None
    z: Band | None
    z_point: str | None
    z_foot: Band | None
    behaviour: str | None
    closure: str | None
    states: tuple[StateSpec, ...]
    serves: tuple[str, ...] = ()
    depth: Band | None = None
    run: Band | None = None
    head_rise: Band | None = None
    bearing: Band | None = None
    fill: str | None = None
    pattern: PatternSpec | None = None
    members: tuple[MemberSpec, ...] = ()
    lining: LiningSpec | None = None
    head_ring: LiningSpec | None = None
    bricking: LiningSpec | None = None
    reveals: LiningSpec | None = None
    leaf: LiningSpec | None = None


@dataclass(frozen=True)
class BagWallSpec:
    name: str
    in_part: str | None
    thickness: Band | None
    height: Band | None
    role: str | None = None
    plan: str | None = None
    runs: str | None = None
    radius: Band | None = None
    x_from: Band | None = None
    x_to: Band | None = None
    y_from: Band | None = None
    y_to: Band | None = None
    z_foot: Band | None = None
    z_top: Band | None = None
    material: str | None = None


@dataclass(frozen=True)
class FlueSpec:
    name: str
    form: str | None
    joins: tuple[str, ...]
    within: tuple[str, ...]
    axis: str | None
    width: Band | None
    height: Band | None
    depth: Band | None
    diameter: Band | None
    area: Band | None
    length: Band | None
    count: Band | None
    z_floor: Band | None
    z_top: Band | None
    x_from: Band | None = None
    x_to: Band | None = None
    x_centre: Band | None = None
    y_centre: Band | None = None
    pattern: PatternSpec | None = None
    members: tuple[MemberSpec, ...] = ()


@dataclass(frozen=True)
class ChimneySectionSpec:
    name: str
    z: Band | None
    shape: str | None
    width: Band | None
    depth: Band | None
    diameter: Band | None
    area: Band | None
    count: Band | None


@dataclass(frozen=True)
class ChimneySpec:
    name: str
    rises_from: str | None
    stands_over: str | None
    stands: str | None
    profile: str | None
    z_foot: Band | None
    z_top: Band | None
    height: Band | None
    sections: tuple[ChimneySectionSpec, ...]
    walls: tuple[LiningSpec, ...]
    x_centre: Band | None = None
    y_centre: Band | None = None
    cap: str | None = None


@dataclass(frozen=True)
class DamperSpec:
    name: str
    form: str | None
    at: tuple[str, ...]
    count: Band | None
    width: Band | None
    height: Band | None
    z: Band | None
    states: tuple[StateSpec, ...]
    pattern: PatternSpec | None = None
    members: tuple[MemberSpec, ...] = ()


@dataclass(frozen=True)
class RestraintSpec:
    name: str
    holds: tuple[str, ...]
    by: str | None
    against: tuple[str, ...]
    count: Band | None
    z_levels: tuple[tuple[str, Band | None], ...]
    size: str | None = None


@dataclass(frozen=True)
class ShellSpec:
    name: str
    covers: tuple[str, ...]
    finish: str | None
    casing: str | None


@dataclass(frozen=True)
class SiteSpec:
    ambient: Band | None
    coldest: Band | None
    elevation: Band | None
    wood_species: str | None
    wood_moisture: Band | None
    wood_moisture_basis: str | None
    wood_heating_value: Band | None
    wood_heating_value_basis: str | None
    wood_library: str | None


@dataclass(frozen=True)
class FuelSpec:
    name: str
    fuel_kind: str | None
    burns_in: tuple[str, ...]
    moisture: Band | None
    heating_value: Band | None
    unit_mass: Band | None
    form: str | None
    species: str | None = None
    grade: str | None = None
    dryness: str | None = None
    library: str | None = None
    moisture_basis: str | None = None
    heating_value_volume: Band | None = None
    heating_value_basis: str | None = None
    heating_value_state: str | None = None
    density: Band | None = None
    composition: tuple[tuple[str, Band | None], ...] = ()
    composition_basis: str | None = None


@dataclass(frozen=True)
class BurnersSpec:
    name: str
    fires: str | None
    burner_type: str | None
    count: Band | None
    rating: Band | None
    pressure: Band | None
    ports: tuple[str, ...]
    fuel: str | None
    model: str | None


@dataclass(frozen=True)
class ElementsSpec:
    name: str
    surfaces: tuple[tuple[str, str | None], ...]
    count: Band | None
    power: Band | None
    voltage: Band | None
    current: Band | None
    breaker: Band | None
    alloy: str | None


@dataclass(frozen=True)
class OilDripSpec:
    name: str
    host: str | None
    through: str | None
    fuel: str | None
    count: Band | None
    rate: Band | None


@dataclass(frozen=True)
class TargetSpec:
    name: str
    zone: str
    cone: str | None
    temperature: Band | None
    is_end: bool


@dataclass(frozen=True)
class StageSpec:
    name: str
    after: str | None
    brings_up: tuple[str, ...]
    fires: tuple[str, ...]
    duration: Band | None


@dataclass(frozen=True)
class SettingSpec:
    name: str
    chamber: str | None
    mass: Band | None
    volume: Band | None
    shelves_per_layer: Band | None = None
    shelf_layers: Band | None = None
    shelf_length: Band | None = None
    shelf_width: Band | None = None
    shelf_thickness: Band | None = None
    shelf_material: str | None = None
    ware_ratio: Band | None = None
    emissivity: Band | None = None


@dataclass(frozen=True)
class FuelUseSpec:
    name: str
    fuel: str | None
    amount: Band | None
    volume: Band | None
    count: Band | None
    unit: str | None


@dataclass(frozen=True)
class FiringSpec:
    draft_kinds: tuple[str, ...]
    atmosphere: str | None
    time: Band | None
    time_is: str | None
    targets: tuple[TargetSpec, ...]
    stages: tuple[StageSpec, ...]
    settings: tuple[SettingSpec, ...]
    fuel_uses: tuple[FuelUseSpec, ...]
    target_time: Band | None = None


@dataclass(frozen=True)
class MixIngredientSpec:
    """One batched ingredient inside a user/studio castable mix (SI units)."""

    ingredient: str | None
    mass: Band | None
    price: Band | None = None
    density: Band | None = None


@dataclass(frozen=True)
class MixMeasuredSpec:
    """Measured test-bar properties overriding recipe estimates (SI units)."""

    fired_density: Band | None = None
    shrinkage: Band | None = None
    fired_to: Band | None = None


@dataclass(frozen=True)
class CastableMixSpec:
    """Resolved SI specification for one ``Design.mixes`` castable recipe."""

    id: str
    name: str | None
    ingredients: tuple[MixIngredientSpec, ...]
    water: Band | None
    foam: Band | None = None
    measured: MixMeasuredSpec | None = None


@dataclass(frozen=True)
class KilnSpec:
    """Complete read-only SI specification for one ADR 0018 design.

    ``climb`` is the dimensionless rise/run slope (``tan θ``); see ``climb_degrees`` for degrees.
    """

    id: str
    name: str
    mode: str
    climb: Band | None
    chambers: tuple[ChamberSpec, ...]
    roofs: tuple[RoofSpec, ...]
    walls: tuple[WallSpec, ...]
    fireboxes: tuple[FireboxSpec, ...]
    openings: tuple[OpeningSpec, ...]
    bag_walls: tuple[BagWallSpec, ...]
    flues: tuple[FlueSpec, ...]
    chimneys: tuple[ChimneySpec, ...]
    dampers: tuple[DamperSpec, ...]
    restraints: tuple[RestraintSpec, ...]
    fuels: tuple[FuelSpec, ...]
    burners: tuple[BurnersSpec, ...]
    elements: tuple[ElementsSpec, ...]
    oil_drips: tuple[OilDripSpec, ...]
    firing: FiringSpec | None
    missing: tuple[MissingField, ...]
    site: SiteSpec | None = None
    shells: tuple[ShellSpec, ...] = ()
    volume: Band | None = None
    posts: tuple[PostSpec, ...] = ()
    movings: tuple[MovingSpec, ...] = ()
    mixes: tuple[CastableMixSpec, ...] = ()

    @property
    def castables(self) -> tuple[CastableMixSpec, ...]:
        """Alias for ``mixes`` used by BOM and statics adapters."""
        return self.mixes

    def mix(self, mix_id: str) -> CastableMixSpec:
        """Look up a castable mix by its ``Design.mixes`` identifier."""
        for m in self.mixes:
            if m.id == mix_id:
                return m
        raise KeyError(f"{self.id}: no castable mix named {mix_id!r}")

    def chamber(self, name: str) -> ChamberSpec:
        for ch in self.chambers:
            if ch.name == name:
                return ch
        raise KeyError(f"{self.id}: no chamber named {name!r}")

    def roofs_over(self, part: str) -> tuple[RoofSpec, ...]:
        return tuple(rf for rf in self.roofs if part in rf.over)

    def shells_covering(self, part: str) -> tuple[ShellSpec, ...]:
        return tuple(sh for sh in self.shells if part in sh.covers or "all" in sh.covers)

    def openings_on(self, part: str, role: str | None = None) -> tuple[OpeningSpec, ...]:
        return tuple(
            op
            for op in self.openings
            if op.host == part and (role is None or op.role == role or role in op.also)
        )

    def fireboxes_for(self, chamber: str) -> tuple[FireboxSpec, ...]:
        return tuple(fb for fb in self.fireboxes if chamber in fb.fires or fb.within == chamber)

    def restraints_on(self, part: str) -> tuple[RestraintSpec, ...]:
        return tuple(
            re
            for re in self.restraints
            if any(h == part or h.startswith(f"{part}.") for h in re.holds)
        )

    @property
    def climb_degrees(self) -> Band | None:
        """Kiln climb angle in degrees, converted from the dimensionless ``climb`` slope."""
        if self.climb is None:
            return None
        return Band(
            lo=math.degrees(math.atan(self.climb.lo)),
            hi=math.degrees(math.atan(self.climb.hi)),
            nominal=(
                None if self.climb.nominal is None else math.degrees(math.atan(self.climb.nominal))
            ),
        )

    def chamber_height(self, name: str) -> Band | None:
        """Derive wall/springline height above floor (m) for chamber ``name``."""
        ch = self.chamber(name)
        z0 = ch.z_floor
        if z0 is None:
            return None
        if ch.z_top is not None:
            return _diff_band(ch.z_top, z0)
        roofs = self.roofs_over(name)
        sp_zs = [sp.z for rf in roofs for sp in rf.springings if sp.z is not None]
        if sp_zs:
            return _diff_band(_envelope_bands(sp_zs), z0)
        w_zs = [w.z_to for w in ch.walls if w.z_to is not None]
        if w_zs:
            return _diff_band(_envelope_bands(w_zs), z0)
        crown_zs = [rf.z_crown for rf in roofs if rf.z_crown is not None]
        if crown_zs:
            return _diff_band(_envelope_bands(crown_zs), z0)
        return None


def _diff_band(hi_b: Band, lo_b: Band) -> Band:
    nom = (
        None
        if hi_b.nominal is None or lo_b.nominal is None
        else max(0.0, hi_b.nominal - lo_b.nominal)
    )
    return Band(lo=max(0.0, hi_b.lo - lo_b.hi), hi=max(0.0, hi_b.hi - lo_b.lo), nominal=nom)


def _envelope_bands(items: Sequence[Band]) -> Band:
    noms = [b.nominal for b in items]
    nom = (
        sum(n for n in noms if n is not None) / len(noms)
        if all(n is not None for n in noms)
        else None
    )
    return Band(lo=min(b.lo for b in items), hi=max(b.hi for b in items), nominal=nom)


def _resolve_band(
    r: Resolver,
    work: Callable[[Resolver], Q],
    unit: str,
    path: str,
    missing: list[MissingField],
) -> Band | None:
    try:
        lo, hi, pt = work(r).span().magnitudes(unit)
        return Band(lo=float(lo), hi=float(hi), nominal=None if pt is None else float(pt))
    except OpenConflictError as exc:
        missing.append(MissingField(path, str(exc)))
        spans: list[tuple[float, float]] = []

        def branch(br: Resolver) -> Q:
            try:
                q = work(br)
                lo_b, hi_b, _ = q.span().magnitudes(unit)
            except OpenConflictError:
                raise
            except NotGivenError, ValueError:
                return const(Q_(0.0, ""))
            spans.append((float(lo_b), float(hi_b)))
            return q

        with contextlib.suppress(NotGivenError, ValueError):  # pragma: no cover - empty conflict
            r.each(branch)
        if not spans:
            return None
        return Band(lo=min(lo for lo, _ in spans), hi=max(hi for _, hi in spans), nominal=None)
    except (NotGivenError, ValueError) as exc:
        missing.append(MissingField(path, str(exc)))
        return None


def _qty(
    r: Resolver,
    v: Valued[Any] | None,
    path: str,
    unit: str,
    missing: list[MissingField],
) -> Band | None:
    if v is None:
        return None
    return _resolve_band(r, lambda res: res.value(v, path), unit, path, missing)


def _quiet_qty(
    r: Resolver,
    v: Valued[Any] | None,
    path: str,
    unit: str,
) -> Band | None:
    """Resolve a valued quantity's written value without recording missing fields."""
    if v is None:
        return None
    ignored: list[MissingField] = []
    return _resolve_band(r, lambda res: res.value(v, path), unit, path, ignored)


def _coord(
    r: Resolver,
    o: Offset | None,
    axis: Axis,
    path: str,
    missing: list[MissingField],
) -> Band | None:
    if o is None:
        return None
    return _resolve_band(r, lambda res: res.coord(o, axis, path), "meter", path, missing)


def _size(
    r: Resolver,
    name: str,
    fieldname: str,
    axis: Axis,
    missing: list[MissingField],
) -> Band | None:
    path = f"{name}.{fieldname}"
    return _resolve_band(r, lambda res: res.size(name, fieldname, axis), "meter", path, missing)


def _word_raw(
    r: Resolver,
    v: Valued[Any] | None,
    path: str,
    missing: list[MissingField],
) -> Any:
    if v is None:
        return None
    try:
        return r.word(v, path)
    except (NotGivenError, OpenConflictError, ValueError) as exc:
        missing.append(MissingField(path, str(exc)))
        return None


def _word(
    r: Resolver,
    v: Valued[Any] | None,
    path: str,
    missing: list[MissingField],
) -> str | None:
    got = _word_raw(r, v, path, missing)
    return None if got is None else str(got)


def _int_word(
    r: Resolver,
    v: Valued[Any] | None,
    path: str,
    missing: list[MissingField],
) -> int | None:
    got = _word_raw(r, v, path, missing)
    return int(got) if isinstance(got, int | float) else None


def _bool_word(
    r: Resolver,
    v: Valued[Any] | None,
    path: str,
    missing: list[MissingField],
) -> bool | None:
    got = _word_raw(r, v, path, missing)
    return bool(got) if isinstance(got, bool) else None


def _str_list(x: Any) -> tuple[str, ...]:
    if isinstance(x, list):
        return tuple(str(item) for item in x)  # pyright: ignore[reportUnknownVariableType]
    if isinstance(x, str):
        return (x,)
    return ()


def _resolve_lining(
    r: Resolver,
    name: str,
    lining: Lining,
    path: str,
    missing: list[MissingField],
) -> LiningSpec:
    layers: list[LayerSpec] = []
    for idx, layer in enumerate(lining.layers or ()):
        lpath = f"{path}.layers[{idx}]"
        layers.append(
            LayerSpec(
                material=layer.material.value or "",
                library=None
                if layer.library is None
                else _word(r, layer.library, f"{lpath}.library", missing),
                mix=layer.mix,
                thickness=_qty(r, layer.thickness, f"{lpath}.thickness", "meter", missing),
                role=_word(r, layer.role, f"{lpath}.role", missing),
                bonded=_bool_word(r, layer.bonded, f"{lpath}.bonded", missing),
                construction=(
                    None
                    if layer.construction is None
                    else _word(r, layer.construction, f"{lpath}.construction", missing)
                ),
            )
        )
    total_thickness = _resolve_band(
        r, lambda res: res.thickness(lining, path), "meter", path, missing
    )
    backing_by = (
        None
        if lining.backing is None
        else _word(r, lining.backing.by, f"{path}.backing.by", missing)
    )
    backing_part = None if lining.backing is None else lining.backing.part
    return LiningSpec(
        name=name,
        faces=tuple(str(f) for f in (lining.faces or ())),
        z_from=_coord(r, lining.z_from, "z", f"{path}.z_from", missing),
        z_to=_coord(r, lining.z_to, "z", f"{path}.z_to", missing),
        total_thickness=total_thickness,
        layers=tuple(layers),
        backing_by=backing_by,
        backing_part=backing_part,
    )


def _opt_lining(
    r: Resolver,
    name: str,
    lining: Lining | None,
    path: str,
    missing: list[MissingField],
) -> LiningSpec | None:
    return None if lining is None else _resolve_lining(r, name, lining, path, missing)


def _springings(
    r: Resolver,
    springings: dict[str, Springing] | None,
    prefix: str,
    missing: list[MissingField],
) -> tuple[SpringingSpec, ...]:
    return tuple(
        SpringingSpec(
            name=sk,
            face=None if not hasattr(sv.face, "named") else str(sv.face.named),  # pyright: ignore[reportAttributeAccessIssue]
            z=_coord(r, sv.z, "z", f"{prefix}.springings.{sk}.z", missing),
        )
        for sk, sv in (springings or {}).items()
    )


def _resolve_states(
    r: Resolver,
    states: list[State] | None,
    path: str,
    missing: list[MissingField],
) -> tuple[StateSpec, ...]:
    out: list[StateSpec] = []
    for idx, st in enumerate(states or ()):
        hours: tuple[float, float] | None = None
        if st.when.hours is not None:
            hours = (float(si(st.when.hours[0], "s")), float(si(st.when.hours[1], "s")))
        open_share = _qty(r, st.open, f"{path}.states[{idx}].open", "", missing)
        out.append(StateSpec(stage=st.when.stage, hours=hours, open_share=open_share, says=st.says))
    return tuple(out)


def _resolve_pattern(
    r: Resolver,
    pat: Pattern | None,
    path: str,
    missing: list[MissingField],
) -> PatternSpec | None:
    if pat is None:
        return None
    if isinstance(pat, Row):
        return PatternSpec(
            kind="row",
            axis=pat.axis,
            first=_coord(r, pat.first, pat.axis, f"{path}.first", missing),
            pitch=_qty(r, pat.pitch, f"{path}.pitch", "meter", missing),
            follows=pat.follows,
        )
    if isinstance(pat, Evenly):
        return PatternSpec(
            kind="evenly",
            axis=pat.axis,
            start=_coord(r, pat.start, pat.axis, f"{path}.start", missing),
            end=_coord(r, pat.end, pat.axis, f"{path}.end", missing),
        )
    if isinstance(pat, Ring):
        return PatternSpec(
            kind="ring",
            radius=_qty(r, pat.radius, f"{path}.radius", "meter", missing),
            radius_to=_word(r, pat.radius_to, f"{path}.radius_to", missing),
            x_centre=_coord(r, pat.x_centre, "x", f"{path}.x_centre", missing),
            y_centre=_coord(r, pat.y_centre, "y", f"{path}.y_centre", missing),
            phase=_qty(r, pat.phase, f"{path}.phase", "radian", missing),
            pitch=_qty(r, pat.pitch, f"{path}.pitch", "meter", missing),
        )
    if isinstance(pat, Grid):
        return PatternSpec(
            kind="grid",
            first_x=_coord(r, pat.first_x, "x", f"{path}.first_x", missing),
            first_y=_coord(r, pat.first_y, "y", f"{path}.first_y", missing),
            pitch_x=_qty(r, pat.pitch_x, f"{path}.pitch_x", "meter", missing),
            pitch_y=_qty(r, pat.pitch_y, f"{path}.pitch_y", "meter", missing),
            along_x=_qty(r, pat.along_x, f"{path}.along_x", "", missing),
            along_y=_qty(r, pat.along_y, f"{path}.along_y", "", missing),
        )
    if isinstance(pat, Loop):
        return PatternSpec(
            kind="loop",
            around=pat.around,
            inset=_qty(r, pat.inset, f"{path}.inset", "meter", missing),
            z=_coord(r, pat.z, "z", f"{path}.z", missing),
            phase_face=None if pat.phase is None else str(pat.phase),
            first=_qty(r, pat.first, f"{path}.first", "meter", missing),
            pitch=_qty(r, pat.pitch, f"{path}.pitch", "meter", missing),
        )
    assert isinstance(pat, Between)
    return PatternSpec(kind="between", of=pat.of)


def _resolve_members(
    r: Resolver,
    mems: list[Member] | None,
    path: str,
    missing: list[MissingField],
) -> tuple[MemberSpec, ...]:
    out: list[MemberSpec] = []
    for idx, m in enumerate(mems or ()):
        mpath = f"{path}.members[{idx}]"
        out.append(
            MemberSpec(
                n=m.n,
                name=m.name,
                at=_str_list(m.at),
                width=_qty(r, m.width, f"{mpath}.width", "meter", missing),
                height=_qty(r, m.height, f"{mpath}.height", "meter", missing),
                length=_qty(r, m.length, f"{mpath}.length", "meter", missing),
                depth=_qty(r, m.depth, f"{mpath}.depth", "meter", missing),
                diameter=_qty(r, m.diameter, f"{mpath}.diameter", "meter", missing),
                x=_coord(r, m.x, "x", f"{mpath}.x", missing),
                y=_coord(r, m.y, "y", f"{mpath}.y", missing),
                z=_coord(r, m.z, "z", f"{mpath}.z", missing),
                bearing=_qty(r, m.bearing, f"{mpath}.bearing", "radian", missing),
                states=_resolve_states(r, m.states, mpath, missing),
            )
        )
    return tuple(out)


def _stretch_spec(
    r: Resolver, ch_name: str, sk: str, st: Stretch, missing: list[MissingField]
) -> FloorStretchSpec:
    prefix = f"{ch_name}.floor.stretches.{sk}"
    return FloorStretchSpec(
        name=sk,
        x_from=_coord(r, st.x_from, "x", f"{prefix}.x_from", missing),
        x_to=_coord(r, st.x_to, "x", f"{prefix}.x_to", missing),
        z=_coord(r, st.z, "z", f"{prefix}.z", missing),
        z_end=_coord(r, st.z_end, "z", f"{prefix}.z_end", missing),
        surface=_word(r, st.surface, f"{prefix}.surface", missing),
    )


def _segment_spec(
    r: Resolver, ch_name: str, ok: str, seg: Segment, missing: list[MissingField]
) -> OutlineSegmentSpec:
    prefix = f"{ch_name}.outline.{ok}"
    return OutlineSegmentSpec(
        name=ok,
        shape=_word(r, seg.shape, f"{prefix}.shape", missing),
        x_from=_coord(r, seg.x_from, "x", f"{prefix}.x_from", missing),
        y_from=_coord(r, seg.y_from, "y", f"{prefix}.y_from", missing),
        z_from=_coord(r, seg.z_from, "z", f"{prefix}.z_from", missing),
        x_to=_coord(r, seg.x_to, "x", f"{prefix}.x_to", missing),
        y_to=_coord(r, seg.y_to, "y", f"{prefix}.y_to", missing),
        z_to=_coord(r, seg.z_to, "z", f"{prefix}.z_to", missing),
        radius=_qty(r, seg.radius, f"{prefix}.radius", "meter", missing),
        bows=_word(r, seg.bows, f"{prefix}.bows", missing),
    )


def _chamber_spec(
    r: Resolver,
    name: str,
    ch: Chamber,
    missing: list[MissingField],
) -> ChamberSpec:
    plan = _word(r, ch.plan, f"{name}.plan", missing)
    stations = tuple(
        PlanStationSpec(
            name=sk,
            x=_coord(r, st.x, "x", f"{name}.stations.{sk}.x", missing),
            width=_qty(r, st.width, f"{name}.stations.{sk}.width", "meter", missing),
        )
        for sk, st in (ch.stations or {}).items()
    )
    floor_stretches = tuple(
        _stretch_spec(r, name, sk, st, missing) for sk, st in ch.floor.stretches.items()
    )
    z_floor = floor_stretches[0].z
    floor_lining = _opt_lining(r, "floor", ch.floor.lining, f"{name}.floor.lining", missing)
    floor_thickness = None if floor_lining is None else floor_lining.total_thickness
    below_val = ch.floor.below.taken.value if not ch.floor.below.open else ch.floor.below_parts()
    walls = tuple(
        _resolve_lining(r, wk, wv, f"{name}.walls.{wk}", missing)
        for wk, wv in (ch.walls or {}).items()
    )
    outline = tuple(
        _segment_spec(r, name, ok, seg, missing) for ok, seg in (ch.outline or {}).items()
    )
    return ChamberSpec(
        name=name,
        plan=plan,
        length=_size(r, name, "length", "x", missing) if ch.length is not None else None,
        width=_size(r, name, "width", "y", missing) if ch.width is not None else None,
        diameter=_size(r, name, "diameter", "y", missing) if ch.diameter is not None else None,
        sides=_int_word(r, ch.sides, f"{name}.sides", missing),
        x_from=_coord(r, ch.x_from, "x", f"{name}.x_from", missing),
        x_centre=_coord(r, ch.x_centre, "x", f"{name}.x_centre", missing),
        y_centre=_coord(r, ch.y_centre, "y", f"{name}.y_centre", missing),
        z_floor=z_floor,
        z_top=_coord(r, ch.z_top, "z", f"{name}.z_top", missing),
        stations=stations,
        floor_surface=_word(r, ch.floor.surface, f"{name}.floor.surface", missing),
        floor_thickness=floor_thickness,
        floor_below=_str_list(below_val),
        walls=walls,
        within=_str_list(ch.within),
        holds=_word(r, ch.holds, f"{name}.holds", missing),
        volume=_qty(r, ch.volume, f"{name}.volume", "m**3", missing),
        across=_word(r, ch.across, f"{name}.across", missing),
        outline=outline,
        floor_stretches=floor_stretches,
        floor_lining=floor_lining,
        written_length=_quiet_qty(r, ch.length, f"{name}.length", "meter"),
        written_width=_quiet_qty(r, ch.width, f"{name}.width", "meter"),
        written_diameter=_quiet_qty(r, ch.diameter, f"{name}.diameter", "meter"),
    )


def _roof_station_spec(
    r: Resolver, rf_name: str, sk: str, st: RoofStation, missing: list[MissingField]
) -> RoofStationSpec:
    prefix = f"{rf_name}.stations.{sk}"
    return RoofStationSpec(
        name=sk,
        x=_coord(r, st.x, "x", f"{prefix}.x", missing),
        profile=None
        if st.profile is None
        else _word(r, st.profile.name, f"{prefix}.profile.name", missing),
        springings=_springings(r, st.springings, prefix, missing),
        rise=_qty(r, st.rise, f"{prefix}.rise", "meter", missing),
        z_crown=_coord(r, st.z_crown, "z", f"{prefix}.z_crown", missing),
        span=_qty(r, st.span, f"{prefix}.span", "meter", missing),
        curve=_word(r, st.curve, f"{prefix}.curve", missing),
        radius=_qty(r, st.radius, f"{prefix}.radius", "meter", missing),
    )


def _roof_spec(r: Resolver, name: str, rf: Roof, missing: list[MissingField]) -> RoofSpec:
    springings = _springings(r, rf.springings, name, missing)
    linings: list[LiningSpec] = []
    if rf.lining is not None:
        linings.append(_resolve_lining(r, "lining", rf.lining, f"{name}.lining", missing))
    for lk, lv in (rf.linings or {}).items():
        linings.append(_resolve_lining(r, lk, lv, f"{name}.linings.{lk}", missing))
    cov_thick = (
        None
        if rf.cover is None
        else _qty(r, rf.cover.thickness, f"{name}.cover.thickness", "meter", missing)
    )
    cov_share: Band | None = None
    if rf.cover is not None:
        if rf.cover.covers_area is not None:
            cov_share = _qty(r, rf.cover.covers_area, f"{name}.cover.covers_area", "", missing)
        elif rf.cover.covers_width is not None:
            cov_share = _qty(r, rf.cover.covers_width, f"{name}.cover.covers_width", "", missing)
    rise = _qty(r, rf.rise, f"{name}.rise", "meter", missing)
    z_crown = _coord(r, rf.z_crown, "z", f"{name}.z_crown", missing)
    sp_zs = [sp.z for sp in springings if sp.z is not None]
    if rise is None and z_crown is not None and sp_zs:
        rise = _diff_band(z_crown, _envelope_bands(sp_zs))
    stations = tuple(
        _roof_station_spec(r, name, sk, st, missing) for sk, st in (rf.stations or {}).items()
    )
    return RoofSpec(
        name=name,
        over=_str_list(rf.over),
        form=_word(r, rf.form, f"{name}.form", missing),
        floor_of=rf.floor_of if isinstance(rf.floor_of, str) else None,
        profile=None
        if rf.profile is None
        else _word(r, rf.profile.name, f"{name}.profile.name", missing),
        spans=_word(r, rf.spans, f"{name}.spans", missing),
        springings=springings,
        rise=rise,
        z_crown=z_crown,
        x_crown=_coord(r, rf.x_crown, "x", f"{name}.x_crown", missing),
        cover_thickness=cov_thick,
        cover_share=cov_share,
        linings=tuple(linings),
        crosses=None if rf.crosses is None else rf.crosses.roof,
        rise_from=rf.rise_from,
        y_crown=_coord(r, rf.y_crown, "y", f"{name}.y_crown", missing),
        stations=stations,
    )


def _firebox_spec(r: Resolver, name: str, fb: Firebox, missing: list[MissingField]) -> FireboxSpec:
    axis = _word(r, fb.axis, f"{name}.axis", missing)
    along_ax: Axis = "y" if axis == "across" else "x"
    across_ax: Axis = "x" if axis == "across" else "y"
    z_floor: Band | None = None
    if fb.floor is not None:
        floor_stretches = tuple(
            _stretch_spec(r, name, fk, st, missing) for fk, st in fb.floor.stretches.items()
        )
    else:
        floor_stretches = ()
    if fb.z_floor is not None:
        z_floor = _coord(r, fb.z_floor, "z", f"{name}.z_floor", missing)
    elif floor_stretches:
        z_floor = floor_stretches[0].z
    walls = tuple(
        _resolve_lining(r, wk, wv, f"{name}.walls.{wk}", missing)
        for wk, wv in (fb.walls or {}).items()
    )
    z_top: Band | None = None
    roof_form: str | None = None
    roof_z_springing: Band | None = None
    roof_rise: Band | None = None
    roof_z_crown: Band | None = None
    if fb.roof is not None:
        roof_form = _word(r, fb.roof.form, f"{name}.roof.form", missing)
        roof_rise = _qty(r, fb.roof.rise, f"{name}.roof.rise", "meter", missing)
        sp_fb = _springings(r, fb.roof.springings, f"{name}.roof", missing)
        sp_fb_zs = [sp.z for sp in sp_fb if sp.z is not None]
        if sp_fb_zs:
            roof_z_springing = _envelope_bands(sp_fb_zs)
        if fb.roof.z_crown is not None:
            roof_z_crown = _coord(r, fb.roof.z_crown, "z", f"{name}.roof.z_crown", missing)
        if roof_form in ARCHED and roof_z_crown is not None:
            z_top = roof_z_crown
        elif fb.roof.z is not None:
            z_top = _coord(r, fb.roof.z, "z", f"{name}.roof.z", missing)
        if z_top is None and fb.roof.points:
            pt_zs = [
                pz
                for pk, pv in fb.roof.points.items()
                if (pz := _coord(r, pv.z, "z", f"{name}.roof.points.{pk}.z", missing)) is not None
            ]
            if pt_zs:
                z_top = _envelope_bands(pt_zs)
        if z_top is None and roof_z_springing is not None and roof_rise is not None:
            z_top = Band(
                lo=roof_z_springing.lo + roof_rise.lo,
                hi=roof_z_springing.hi + roof_rise.hi,
                nominal=(
                    None
                    if roof_z_springing.nominal is None or roof_rise.nominal is None
                    else roof_z_springing.nominal + roof_rise.nominal
                ),
            )
    if z_top is None and walls:
        w_zs = [w.z_to for w in walls if w.z_to is not None]
        if w_zs:
            z_top = _envelope_bands(w_zs)
    grate_z = None if fb.grate is None else _coord(r, fb.grate.z, "z", f"{name}.grate.z", missing)
    grate_area = (
        None if fb.grate is None else _qty(r, fb.grate.area, f"{name}.grate.area", "m**2", missing)
    )
    bar_thick = (
        None
        if fb.grate is None or fb.grate.bars is None
        else _qty(r, fb.grate.bars.width, f"{name}.grate.bars.width", "meter", missing)
    )
    return FireboxSpec(
        name=name,
        fires=_str_list(fb.fires),
        role=_word(r, fb.role, f"{name}.role", missing),
        lies=_word(r, fb.lies, f"{name}.lies", missing),
        within=fb.within,
        shares=tuple(fb.shares or ()),
        axis=axis,
        stoking_faces=tuple(str(f) for f in (fb.stoking.faces or ())),
        length=_size(r, name, "length", along_ax, missing) if fb.length is not None else None,
        width=_size(r, name, "width", across_ax, missing) if fb.width is not None else None,
        diameter=_size(r, name, "diameter", "y", missing) if fb.diameter is not None else None,
        height=_qty(r, fb.height, f"{name}.height", "meter", missing),
        x_from=_coord(r, fb.x_from, "x", f"{name}.x_from", missing),
        x_centre=_coord(r, fb.x_centre, "x", f"{name}.x_centre", missing),
        y_centre=_coord(r, fb.y_centre, "y", f"{name}.y_centre", missing),
        z_floor=z_floor,
        z_top=z_top,
        grate_z=grate_z,
        grate_area=grate_area,
        bar_thickness=bar_thick,
        walls=walls,
        plan=_word(r, fb.plan, f"{name}.plan", missing),
        floor_stretches=floor_stretches,
        roof_form=roof_form,
        roof_z_springing=roof_z_springing,
        roof_rise=roof_rise,
        roof_z_crown=roof_z_crown,
    )


def _opening_spec(r: Resolver, name: str, op: Opening, missing: list[MissingField]) -> OpeningSpec:
    z_foot: Band | None = (
        None
        if op.z is None
        else _resolve_band(
            r, lambda res: res.opening_foot(name), "meter", f"{name}.z_foot", missing
        )
    )
    return OpeningSpec(
        name=name,
        role=_word(r, op.role, f"{name}.role", missing),
        also=_str_list(op.also),
        host=op.host,
        face=None if op.on is None else str(op.on),
        joins=_str_list(op.joins),
        shape=_word(r, op.shape, f"{name}.shape", missing),
        width=_qty(r, op.width, f"{name}.width", "meter", missing),
        height=_qty(r, op.height, f"{name}.height", "meter", missing),
        length=_qty(r, op.length, f"{name}.length", "meter", missing),
        diameter=_qty(r, op.diameter, f"{name}.diameter", "meter", missing),
        area=_qty(r, op.area, f"{name}.area", "m**2", missing),
        total_area=_qty(r, op.total_area, f"{name}.total_area", "m**2", missing),
        count=_qty(r, op.count, f"{name}.count", "", missing),
        x=_coord(r, op.x, "x", f"{name}.x", missing),
        y=_coord(r, op.y, "y", f"{name}.y", missing),
        z=_coord(r, op.z, "z", f"{name}.z", missing),
        z_point=_word(r, op.z_point, f"{name}.z_point", missing),
        z_foot=z_foot,
        behaviour=_word(r, op.behaviour, f"{name}.behaviour", missing),
        closure=_word(r, op.closure, f"{name}.closure", missing),
        states=_resolve_states(r, op.states, name, missing),
        serves=_str_list(op.serves),
        depth=_qty(r, op.depth, f"{name}.depth", "meter", missing),
        run=_qty(r, op.run, f"{name}.run", "meter", missing),
        head_rise=_qty(r, op.head_rise, f"{name}.head_rise", "meter", missing),
        bearing=_qty(r, op.bearing, f"{name}.bearing", "radian", missing),
        fill=_word(r, op.fill, f"{name}.fill", missing),
        pattern=_resolve_pattern(r, op.pattern, f"{name}.pattern", missing),
        members=_resolve_members(r, op.members, name, missing),
        lining=_opt_lining(r, "lining", op.lining, f"{name}.lining", missing),
        head_ring=_opt_lining(r, "head_ring", op.head_ring, f"{name}.head_ring", missing),
        bricking=_opt_lining(r, "bricking", op.bricking, f"{name}.bricking", missing),
        reveals=_opt_lining(r, "reveals", op.reveals, f"{name}.reveals", missing),
        leaf=_opt_lining(r, "leaf", op.leaf, f"{name}.leaf", missing),
    )


def _section_spec(
    r: Resolver,
    part_name: str,
    sec_name: str,
    sec: ChimneySection,
    missing: list[MissingField],
) -> ChimneySectionSpec:
    path = f"{part_name}.sections.{sec_name}"
    return ChimneySectionSpec(
        name=sec_name,
        z=_coord(r, sec.z, "z", f"{path}.z", missing),
        shape=_word(r, sec.shape, f"{path}.shape", missing),
        width=_qty(r, sec.width, f"{path}.width", "meter", missing),
        depth=_qty(r, sec.depth, f"{path}.depth", "meter", missing),
        diameter=_qty(r, sec.diameter, f"{path}.diameter", "meter", missing),
        area=_qty(r, sec.area, f"{path}.area", "m**2", missing),
        count=_qty(r, sec.count, f"{path}.count", "", missing),
    )


def _mixes_spec(
    r: Resolver,
    design: Design,
    missing: list[MissingField],
) -> tuple[CastableMixSpec, ...]:
    out: list[CastableMixSpec] = []
    for mix_id, mix in design.mixes.items():
        base = f"mixes.{mix_id}"
        parts = tuple(
            MixIngredientSpec(
                ingredient=_word(
                    r, item.ingredient, f"{base}.ingredients[{idx}].ingredient", missing
                ),
                mass=_qty(r, item.mass, f"{base}.ingredients[{idx}].mass", "kilogram", missing),
                price=_qty(r, item.price, f"{base}.ingredients[{idx}].price", "USD/kg", missing),
                density=_qty(
                    r, item.density, f"{base}.ingredients[{idx}].density", "kg/m**3", missing
                ),
            )
            for idx, item in enumerate(mix.ingredients)
        )
        measured: MixMeasuredSpec | None = None
        if mix.measured is not None:
            measured = MixMeasuredSpec(
                fired_density=_qty(
                    r,
                    mix.measured.fired_density,
                    f"{base}.measured.fired_density",
                    "kg/m**3",
                    missing,
                ),
                shrinkage=_qty(
                    r, mix.measured.shrinkage, f"{base}.measured.shrinkage", "", missing
                ),
                fired_to=_qty(
                    r, mix.measured.fired_to, f"{base}.measured.fired_to", "kelvin", missing
                ),
            )
        out.append(
            CastableMixSpec(
                id=mix_id,
                name=_word(r, mix.name, f"{base}.name", missing),
                ingredients=parts,
                water=_qty(r, mix.water, f"{base}.water", "kilogram", missing),
                foam=_qty(r, mix.foam, f"{base}.foam", "", missing),
                measured=measured,
            )
        )
    return tuple(out)


def _site_spec(r: Resolver, design: Design, missing: list[MissingField]) -> SiteSpec | None:
    site = design.site
    ref = design.reference
    if site is None and (ref is None or ref.elevation is None):
        return None
    if site is not None and site.elevation is not None:
        elev_src = site.elevation
        elev_path = "site.elevation"
    else:
        elev_src = None if ref is None else ref.elevation
        elev_path = "reference.elevation"
    wood = None if site is None else site.wood
    return SiteSpec(
        ambient=None if site is None else _qty(r, site.ambient, "site.ambient", "kelvin", missing),
        coldest=None if site is None else _qty(r, site.coldest, "site.coldest", "kelvin", missing),
        elevation=_qty(r, elev_src, elev_path, "meter", missing),
        wood_species=None if wood is None else _word(r, wood.species, "site.wood.species", missing),
        wood_moisture=None
        if wood is None
        else _qty(r, wood.moisture, "site.wood.moisture", "", missing),
        wood_moisture_basis=None
        if wood is None
        else _word(r, wood.moisture_basis, "site.wood.moisture_basis", missing),
        wood_heating_value=None
        if wood is None
        else _qty(r, wood.heating_value, "site.wood.heating_value", "J/kg", missing),
        wood_heating_value_basis=None
        if wood is None
        else _word(r, wood.heating_value_basis, "site.wood.heating_value_basis", missing),
        wood_library=None if wood is None else _word(r, wood.library, "site.wood.library", missing),
    )


def _firing_spec(r: Resolver, design: Design, missing: list[MissingField]) -> FiringSpec | None:
    f = design.firing
    if f is None:
        return None
    end_keys = {k for keys in end_targets(f).values() for k in keys}
    targets = tuple(
        TargetSpec(
            name=tk,
            zone=zone_of(tv),
            cone=_word(r, tv.cone, f"firing.targets.{tk}.cone", missing),
            temperature=_qty(
                r, tv.temperature, f"firing.targets.{tk}.temperature", "kelvin", missing
            ),
            is_end=tk in end_keys,
        )
        for tk, tv in (f.targets or {}).items()
    )
    stages = tuple(
        StageSpec(
            name=sk,
            after=sv.after,
            brings_up=tuple(sv.brings_up),
            fires=tuple(sv.fires),
            duration=_qty(r, sv.duration, f"firing.stages.{sk}.duration", "second", missing),
        )
        for sk, sv in (f.stages or {}).items()
    )
    settings = tuple(
        SettingSpec(
            name=sk,
            chamber=sv.chamber if isinstance(sv.chamber, str) else None,
            mass=_qty(r, sv.mass, f"firing.settings.{sk}.mass", "kilogram", missing),
            volume=_qty(r, sv.volume, f"firing.settings.{sk}.volume", "m**3", missing),
            shelves_per_layer=(
                None
                if sv.shelves is None
                else _qty(
                    r, sv.shelves.per_layer, f"firing.settings.{sk}.shelves.per_layer", "", missing
                )
            ),
            shelf_layers=(
                None
                if sv.shelves is None
                else _qty(r, sv.shelves.layers, f"firing.settings.{sk}.shelves.layers", "", missing)
            ),
            shelf_length=(
                None
                if sv.shelves is None
                else _qty(
                    r, sv.shelves.length, f"firing.settings.{sk}.shelves.length", "meter", missing
                )
            ),
            shelf_width=(
                None
                if sv.shelves is None
                else _qty(
                    r, sv.shelves.width, f"firing.settings.{sk}.shelves.width", "meter", missing
                )
            ),
            shelf_thickness=(
                None
                if sv.shelves is None
                else _qty(
                    r,
                    sv.shelves.thickness,
                    f"firing.settings.{sk}.shelves.thickness",
                    "meter",
                    missing,
                )
            ),
            shelf_material=(
                None
                if sv.shelves is None
                else _word(
                    r, sv.shelves.material, f"firing.settings.{sk}.shelves.material", missing
                )
            ),
            ware_ratio=_qty(r, sv.ware_ratio, f"firing.settings.{sk}.ware_ratio", "", missing),
        )
        for sk, sv in (f.settings or {}).items()
    )
    fuel_uses = tuple(
        FuelUseSpec(
            name=fk,
            fuel=fv.fuel if isinstance(fv.fuel, str) else None,
            amount=_qty(r, fv.amount, f"firing.fuel.{fk}.amount", "kilogram", missing),
            volume=_qty(r, fv.volume, f"firing.fuel.{fk}.volume", "m**3", missing),
            count=_qty(r, fv.count, f"firing.fuel.{fk}.count", "", missing),
            unit=_word(r, fv.unit, f"firing.fuel.{fk}.unit", missing),
        )
        for fk, fv in (f.fuel or {}).items()
    )
    return FiringSpec(
        draft_kinds=tuple(f.draft.taken_kinds or ()),
        atmosphere=_word(r, f.atmosphere, "firing.atmosphere", missing),
        time=_qty(r, f.time, "firing.time", "second", missing),
        time_is=_word(r, f.time_is, "firing.time_is", missing),
        targets=targets,
        stages=stages,
        settings=settings,
        fuel_uses=fuel_uses,
        target_time=_qty(r, f.target_time, "firing.target_time", "second", missing),
    )


def from_design(design: Design) -> KilnSpec:
    """Resolve one loaded ADR 0018 ``Design`` into a read-only ``KilnSpec`` in SI units."""
    r = Resolver(design)
    missing: list[MissingField] = []
    chambers: list[ChamberSpec] = []
    roofs: list[RoofSpec] = []
    walls: list[WallSpec] = []
    fireboxes: list[FireboxSpec] = []
    openings: list[OpeningSpec] = []
    bag_walls: list[BagWallSpec] = []
    flues: list[FlueSpec] = []
    chimneys: list[ChimneySpec] = []
    dampers: list[DamperSpec] = []
    restraints: list[RestraintSpec] = []
    shells: list[ShellSpec] = []
    fuels: list[FuelSpec] = []
    burners: list[BurnersSpec] = []
    elements: list[ElementsSpec] = []
    oil_drips: list[OilDripSpec] = []
    posts: list[PostSpec] = []
    movings: list[MovingSpec] = []

    for name, part in design.parts.items():
        if isinstance(part, Chamber):
            chambers.append(_chamber_spec(r, name, part, missing))
        elif isinstance(part, Roof):
            roofs.append(_roof_spec(r, name, part, missing))
        elif isinstance(part, Wall):
            lin = _resolve_lining(r, name, part.lining, f"{name}.lining", missing)
            walls.append(
                WallSpec(
                    name=name,
                    between=_str_list(part.between),
                    runs=_word(r, part.runs, f"{name}.runs", missing),
                    thickness=lin.total_thickness,
                    lining=lin,
                    x_face=_coord(r, part.x_face, "x", f"{name}.x_face", missing),
                    y_face=_coord(r, part.y_face, "y", f"{name}.y_face", missing),
                    x_from=_coord(r, part.x_from, "x", f"{name}.x_from", missing),
                    x_to=_coord(r, part.x_to, "x", f"{name}.x_to", missing),
                    y_from=_coord(r, part.y_from, "y", f"{name}.y_from", missing),
                    y_to=_coord(r, part.y_to, "y", f"{name}.y_to", missing),
                    z_foot=_coord(r, part.z_foot, "z", f"{name}.z_foot", missing),
                    z_top=_coord(r, part.z_top, "z", f"{name}.z_top", missing),
                )
            )
        elif isinstance(part, Firebox):
            fireboxes.append(_firebox_spec(r, name, part, missing))
        elif isinstance(part, Opening):
            openings.append(_opening_spec(r, name, part, missing))
        elif isinstance(part, BagWall):
            bag_walls.append(
                BagWallSpec(
                    name=name,
                    in_part=part.in_ if isinstance(part.in_, str) else None,
                    thickness=_qty(r, part.thickness, f"{name}.thickness", "meter", missing),
                    height=_qty(r, part.height, f"{name}.height", "meter", missing),
                    role=_word(r, part.role, f"{name}.role", missing),
                    plan=_word(r, part.plan, f"{name}.plan", missing),
                    runs=_word(r, part.runs, f"{name}.runs", missing),
                    radius=_qty(r, part.radius, f"{name}.radius", "meter", missing),
                    x_from=_coord(r, part.x_from, "x", f"{name}.x_from", missing),
                    x_to=_coord(r, part.x_to, "x", f"{name}.x_to", missing),
                    y_from=_coord(r, part.y_from, "y", f"{name}.y_from", missing),
                    y_to=_coord(r, part.y_to, "y", f"{name}.y_to", missing),
                    z_foot=_coord(r, part.z_foot, "z", f"{name}.z_foot", missing),
                    z_top=_coord(r, part.z_top, "z", f"{name}.z_top", missing),
                    material=_word(r, part.material, f"{name}.material", missing),
                )
            )
        elif isinstance(part, Flue):
            flues.append(
                FlueSpec(
                    name=name,
                    form=_word(r, part.form, f"{name}.form", missing),
                    joins=_str_list(part.joins),
                    within=_str_list(part.within),
                    axis=_word(r, part.axis, f"{name}.axis", missing),
                    width=_qty(r, part.width, f"{name}.width", "meter", missing),
                    height=_qty(r, part.height, f"{name}.height", "meter", missing),
                    depth=_qty(r, part.depth, f"{name}.depth", "meter", missing),
                    diameter=_qty(r, part.diameter, f"{name}.diameter", "meter", missing),
                    area=_qty(r, part.area, f"{name}.area", "m**2", missing),
                    length=_qty(r, part.length, f"{name}.length", "meter", missing),
                    count=_qty(r, part.count, f"{name}.count", "", missing),
                    z_floor=_coord(r, part.z_floor, "z", f"{name}.z_floor", missing),
                    z_top=_coord(r, part.z_top, "z", f"{name}.z_top", missing),
                    x_from=_coord(r, part.x_from, "x", f"{name}.x_from", missing),
                    x_to=_coord(r, part.x_to, "x", f"{name}.x_to", missing),
                    x_centre=_coord(r, part.x_centre, "x", f"{name}.x_centre", missing),
                    y_centre=_coord(r, part.y_centre, "y", f"{name}.y_centre", missing),
                    pattern=_resolve_pattern(r, part.pattern, f"{name}.pattern", missing),
                    members=_resolve_members(r, part.members, name, missing),
                )
            )
        elif isinstance(part, Chimney):
            ch_walls = tuple(
                _resolve_lining(r, wk, wv, f"{name}.walls.{wk}", missing)
                for wk, wv in (part.walls or {}).items()
            )
            sections = tuple(
                _section_spec(r, name, sk, sv, missing) for sk, sv in (part.sections or {}).items()
            )
            z_foot = _coord(r, part.z_foot, "z", f"{name}.z_foot", missing)
            z_top = _coord(r, part.z_top, "z", f"{name}.z_top", missing)
            height = _qty(r, part.height, f"{name}.height", "meter", missing)
            if height is None and z_foot is not None and z_top is not None:
                height = _diff_band(z_top, z_foot)
            chimneys.append(
                ChimneySpec(
                    name=name,
                    rises_from=part.rises_from,
                    stands_over=part.stands_over,
                    stands=_word(r, part.stands, f"{name}.stands", missing),
                    profile=_word(r, part.profile, f"{name}.profile", missing),
                    z_foot=z_foot,
                    z_top=z_top,
                    height=height,
                    sections=sections,
                    walls=ch_walls,
                    x_centre=_coord(r, part.x_centre, "x", f"{name}.x_centre", missing),
                    y_centre=_coord(r, part.y_centre, "y", f"{name}.y_centre", missing),
                    cap=_word(r, part.cap, f"{name}.cap", missing),
                )
            )
        elif isinstance(part, Damper):
            dampers.append(
                DamperSpec(
                    name=name,
                    form=_word(r, part.form, f"{name}.form", missing),
                    at=_str_list(part.at),
                    count=_qty(r, part.count, f"{name}.count", "", missing),
                    width=_qty(r, part.width, f"{name}.width", "meter", missing),
                    height=_qty(r, part.height, f"{name}.height", "meter", missing),
                    z=_coord(r, part.z, "z", f"{name}.z", missing),
                    states=_resolve_states(r, part.states, name, missing),
                    pattern=_resolve_pattern(r, part.pattern, f"{name}.pattern", missing),
                    members=_resolve_members(r, part.members, name, missing),
                )
            )
        elif isinstance(part, Restraint):
            z_levels = tuple(
                (zk, _coord(r, zv, "z", f"{name}.z_levels.{zk}", missing))
                for zk, zv in (part.z_levels or {}).items()
            )
            restraints.append(
                RestraintSpec(
                    name=name,
                    holds=_str_list(part.holds),
                    by=_word(r, part.by, f"{name}.by", missing),
                    against=_str_list(part.against),
                    count=_qty(r, part.count, f"{name}.count", "", missing),
                    z_levels=z_levels,
                    size=_word(r, part.size, f"{name}.size", missing),
                )
            )
        elif isinstance(part, Shell):
            shells.append(
                ShellSpec(
                    name=name,
                    covers=_str_list(part.covers),
                    finish=_word(r, part.finish, f"{name}.finish", missing),
                    casing=_word(r, part.casing, f"{name}.casing", missing),
                )
            )
        elif isinstance(part, Fuel):
            composition = tuple(
                (ck, _qty(r, cv, f"{name}.composition.{ck}", "", missing))
                for ck, cv in (part.composition or {}).items()
            )
            fuels.append(
                FuelSpec(
                    name=name,
                    fuel_kind=_word(r, part.fuel, f"{name}.fuel", missing),
                    burns_in=_str_list(part.burns_in),
                    moisture=_qty(r, part.moisture, f"{name}.moisture", "", missing),
                    heating_value=_qty(
                        r, part.heating_value, f"{name}.heating_value", "J/kg", missing
                    ),
                    unit_mass=None
                    if part.unit is None
                    else _qty(r, part.unit.mass, f"{name}.unit.mass", "kilogram", missing),
                    form=_word(r, part.form, f"{name}.form", missing),
                    species=_word(r, part.species, f"{name}.species", missing),
                    grade=_word(r, part.grade, f"{name}.grade", missing),
                    dryness=_word(r, part.dryness, f"{name}.dryness", missing),
                    library=_word(r, part.library, f"{name}.library", missing),
                    moisture_basis=_word(r, part.moisture_basis, f"{name}.moisture_basis", missing),
                    heating_value_volume=_qty(
                        r,
                        part.heating_value_volume,
                        f"{name}.heating_value_volume",
                        "J/m**3",
                        missing,
                    ),
                    heating_value_basis=_word(
                        r, part.heating_value_basis, f"{name}.heating_value_basis", missing
                    ),
                    heating_value_state=_word(
                        r, part.heating_value_state, f"{name}.heating_value_state", missing
                    ),
                    density=_qty(r, part.density, f"{name}.density", "kg/m**3", missing),
                    composition=composition,
                    composition_basis=_word(
                        r, part.composition_basis, f"{name}.composition_basis", missing
                    ),
                )
            )
        elif isinstance(part, Burners):
            burners.append(
                BurnersSpec(
                    name=name,
                    fires=part.fires if isinstance(part.fires, str) else None,
                    burner_type=_word(r, part.type, f"{name}.type", missing),
                    count=_qty(r, part.count, f"{name}.count", "", missing),
                    rating=_qty(r, part.rating, f"{name}.rating", "watt", missing),
                    pressure=_qty(r, part.pressure, f"{name}.pressure", "pascal", missing),
                    ports=_str_list(part.ports),
                    fuel=part.fuel if isinstance(part.fuel, str) else None,
                    model=_word(r, part.model, f"{name}.model", missing),
                )
            )
        elif isinstance(part, Elements):
            surfaces = tuple(
                (s.part, None if s.named is None else str(s.named))
                for s in (part.in_ if isinstance(part.in_, list) else ())
            )
            elements.append(
                ElementsSpec(
                    name=name,
                    surfaces=surfaces,
                    count=_qty(r, part.count, f"{name}.count", "", missing),
                    power=_qty(r, part.power, f"{name}.power", "watt", missing),
                    voltage=None
                    if part.supply is None
                    else _qty(r, part.supply.voltage, f"{name}.supply.voltage", "volt", missing),
                    current=None
                    if part.supply is None
                    else _qty(r, part.supply.current, f"{name}.supply.current", "ampere", missing),
                    breaker=None
                    if part.supply is None
                    else _qty(r, part.supply.breaker, f"{name}.supply.breaker", "ampere", missing),
                    alloy=_word(r, part.alloy, f"{name}.alloy", missing),
                )
            )
        elif isinstance(part, OilDrip):
            oil_drips.append(
                OilDripSpec(
                    name=name,
                    host=part.in_ if isinstance(part.in_, str) else None,
                    through=part.through,
                    fuel=part.fuel if isinstance(part.fuel, str) else None,
                    count=_qty(r, part.count, f"{name}.count", "", missing),
                    rate=_qty(r, part.rate, f"{name}.rate", "m**3/second", missing),
                )
            )
        elif isinstance(part, Post):
            posts.append(
                PostSpec(
                    name=name,
                    in_part=part.in_ if isinstance(part.in_, str) else None,
                    x=_coord(r, part.x, "x", f"{name}.x", missing),
                    y=_coord(r, part.y, "y", f"{name}.y", missing),
                    width=_qty(r, part.width, f"{name}.width", "meter", missing),
                    depth=_qty(r, part.depth, f"{name}.depth", "meter", missing),
                    z_foot=_coord(r, part.z_foot, "z", f"{name}.z_foot", missing),
                    z_top=_coord(r, part.z_top, "z", f"{name}.z_top", missing),
                    material=_word(r, part.material, f"{name}.material", missing),
                )
            )
        elif isinstance(part, Moving):
            movings.append(
                MovingSpec(
                    name=name,
                    form=_word(r, part.form, f"{name}.form", missing),
                    moves=_str_list(part.moves),
                    runs_on=_word(r, part.runs_on, f"{name}.runs_on", missing),
                    carriers=_qty(r, part.carriers, f"{name}.carriers", "", missing),
                    width=_qty(r, part.width, f"{name}.width", "meter", missing),
                    length=_qty(r, part.length, f"{name}.length", "meter", missing),
                )
            )

    return KilnSpec(
        id=design.reference.kiln if design.reference is not None else design.name.lower(),
        name=design.name,
        mode=design.mode,
        climb=_qty(r, design.climb, "climb", "", missing),
        chambers=tuple(chambers),
        roofs=tuple(roofs),
        walls=tuple(walls),
        fireboxes=tuple(fireboxes),
        openings=tuple(openings),
        bag_walls=tuple(bag_walls),
        flues=tuple(flues),
        chimneys=tuple(chimneys),
        dampers=tuple(dampers),
        restraints=tuple(restraints),
        fuels=tuple(fuels),
        burners=tuple(burners),
        elements=tuple(elements),
        oil_drips=tuple(oil_drips),
        firing=_firing_spec(r, design, missing),
        missing=tuple(missing),
        site=_site_spec(r, design, missing),
        shells=tuple(shells),
        volume=_quiet_qty(r, design.volume, "volume", "m**3"),
        posts=tuple(posts),
        movings=tuple(movings),
        mixes=_mixes_spec(r, design, missing),
    )


def load_spec(path: str | Path) -> KilnSpec:
    """Load an ADR 0018 YAML file and resolve it into a ``KilnSpec``."""
    return from_design(load(Path(path)))


def reference_specs(folder: Path | None = None) -> dict[str, KilnSpec]:
    """Load and resolve every ``reference`` kiln in ``examples/archive/design2/``, keyed by id."""
    root = DEFAULT_DESIGN2_DIR if folder is None else Path(folder)
    specs: dict[str, KilnSpec] = {}
    for path in sorted(root.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("mode") != "reference":  # pyright: ignore[reportUnknownMemberType]
            continue
        spec = from_design(load(path))
        specs[spec.id] = spec
    return specs


def reference_facts(design: Design | str | Path) -> list[dict[str, Any]]:
    """Return the source-tracked fact list for a ``Design`` or ADR 0018 YAML path."""
    loaded = design if isinstance(design, Design) else load(Path(design))
    return _design2_facts(loaded)
