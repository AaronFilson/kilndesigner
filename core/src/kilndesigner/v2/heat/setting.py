"""Sourced setting-band rules (ware mass, furniture shelves, clearances, emissivity) for v2.

Translates the sourced setting model (`docs/research/kiln-settings.md`, ADR 0017 decision 11)
into pure engine code operating directly on ``KilnSpec`` without importing ``kilndesigner.model``.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Literal

from kilndesigner.outline import Arc, Line, Outline
from kilndesigner.units import Q_, si
from kilndesigner.v2.errors import NotModelledError, OutOfRangeError
from kilndesigner.v2.heat import sources as src
from kilndesigner.v2.spec import Band, ChamberSpec, KilnSpec, RoofSpec
from kilndesigner.working import Step

IN = 0.0254
type End = Literal["least", "nominal", "most"]
type Point3 = tuple[float, float, float]

# --- Sourced setting constants (docs/research/kiln-settings.md) ----------------------------------

WARE_DENSITY = (60.0, 260.0)  # kg/m³ of fired chamber volume (EU BREF; Paragon 160 kg/m³ inside)
WARE_SOURCE = (
    "kiln-settings.md §2: EU BREF Ceramic Manufacturing Industry 2007, Tables 2.17, 2.18, 2.23 and "
    "§2.3.8 (60–260 kg/m³ setting density, ware without furniture over fired chamber volume)"
)
SHELF_SQ_IN = 12 * 24  # 288 in² reference shelf area
SHELF_LB = (8.0, 22.0)  # lb per 12 × 24 in shelf (Advancer 8 lb to 1 in SiC 22 lb)
SHELF_1IN_LB = (20.5, 22.0)  # 1 in mullite to SiC shelves (Olsen pp.33–35)
SHELF_THICKNESS = (0.3125 * IN, 1.0 * IN)  # 5/16 in Advancer to 1 in SiC (kiln-settings.md §3)
SHELF_SOURCE = (
    "Olsen pp.33–35 (kiln-settings.md §3): 12 × 24 in shelves, Advancer 8 lb (5/16 in) to "
    "silicon carbide 22 lb (1 in)"
)
LAYER_PITCH = 6.75 * IN  # Skutt KM-1027 furniture kit: 4 layers in 27 in (kiln-settings.md §3)
LAYER_SOURCE = (
    "Skutt KM-1027 furniture kit (kiln-settings.md §3): 1 setter layer to 1 layer every 6¾ in"
)
COMBUSTION_SPACE = (4.5 * IN, 6.0 * IN)  # Olsen p.171: 4½ in (2½–3 in tips) to 6 in (4 in tips)
UNDER_SHELF = 2.5 * IN  # Olsen p.172: at least 2½ in between setter shelf and floor
CLEARANCE_SOURCE = (
    "Olsen pp.74, 171–172 (kiln-settings.md §4): 4½–6 in combustion space, 2½ in under setter shelf"
)
MIN_HEIGHT = 2.0 * IN  # minimum practical stacking height (2 in)
EMISSIVITY = (0.52, 0.77)  # Jackson et al. 1994 (0.52–0.54) to Osborn 1985 (0.77)
EMISSIVITY_NOMINAL = 0.75  # Sparrow & Cess via Lienhard Table 10.1 (fireclay brick at 980 °C)
EMISSIVITY_SOURCE = (
    "radiation-exchange.md §5.1: fired clay 0.52–0.54 (Jackson et al. 1994) to low-alumina fire "
    "brick 0.77 at 1273 K (Osborn 1985); fireclay brick 0.75 at 980 °C (Sparrow and Cess) nominal"
)
SETTING_GAP = src.SETTING_GAP
SETTING_GAP_NOTE = src.SETTING_GAP_NOTE
UPDRAFT = ("up",)
SCALES = tuple(1.0 - 0.05 * k for k in range(15))


def kg_per_m2(lb: float) -> float:
    """Convert a 12 × 24 in shelf's weight (lb) to areal density (kg/m²)."""
    return float(si(Q_(lb, "lb"), "kg") / si(Q_(SHELF_SQ_IN, "in**2"), "m**2"))


@dataclass(frozen=True)
class Envelope:
    """A chamber's stacking box (m in chamber frame), plan area (m²), height (m), and derivation."""

    lo: Point3
    hi: Point3
    how: str

    @property
    def plan(self) -> float:
        return (self.hi[0] - self.lo[0]) * (self.hi[1] - self.lo[1])

    @property
    def height(self) -> float:
        return self.hi[2] - self.lo[2]


@dataclass(frozen=True)
class MassBand:
    """A chamber's setting mass band (kg): ware and furniture shelf bounds and derivation."""

    ware: tuple[float, float]
    shelves: tuple[float, float]
    how: str
    layers: tuple[int, int] = (1, 1)
    ware_nominal: float | None = None

    @property
    def low(self) -> float:
        return self.ware[0] + self.shelves[0]

    @property
    def high(self) -> float:
        return self.ware[1] + self.shelves[1]

    @property
    def mid(self) -> float:
        w = self.ware_nominal if self.ware_nominal is not None else 0.5 * sum(self.ware)
        return w + 0.5 * sum(self.shelves)


@dataclass(frozen=True)
class Load:
    """Setting load matching ``kilndesigner.v2.heat.kiln.Load`` with derivation ``Step``s."""

    mass: float
    lo: Point3
    hi: Point3
    emissivity: float
    reference: str
    gap: float = src.SETTING_GAP[1]
    steps: tuple[Step, ...] = ()


_WARE_HOLDS = frozenset({"ware", "ware-and-fire"})


@dataclass(frozen=True)
class _ChamberGeom:
    plan_kind: Literal["rectangle", "circle", "oval", "outline"]
    length: float
    width: float
    plan_area: float
    wall_h: float
    roof_form: str
    roof_rise: float
    roof_spans: str | None
    volume: float
    cross_wall_h: float = 0.0
    cross_rise: float = 0.0


def _band_finite(band: Band | None) -> float | None:
    if band is None:
        return None
    if not (math.isfinite(band.lo) and math.isfinite(band.hi) and math.isfinite(band.point)):
        return None
    return float(band.point)


def _finite(band: Band | None, label: str) -> float:
    if band is None:
        raise NotModelledError(f"{label}: missing from KilnSpec")
    val = _band_finite(band)
    if val is None:
        raise NotModelledError(f"{label}: unbounded band [{band.lo}, {band.hi}]")
    return val


def _positive(band: Band | None, label: str) -> float:
    val = _finite(band, label)
    if val <= 0.0:
        raise NotModelledError(f"{label}: must be positive, got {val:g}")
    return val


def _is_ware_chamber(ch: ChamberSpec) -> bool:
    return (ch.holds is None or ch.holds in _WARE_HOLDS) and _band_finite(ch.z_floor) is not None


def _select_chamber(spec: KilnSpec, chamber_name: str | None) -> ChamberSpec:
    if not spec.chambers:
        raise NotModelledError(f"{spec.id}: spec defines no chambers")
    if chamber_name is None:
        first = spec.chambers[0]
        if _band_finite(first.z_floor) is not None:
            return first
        for ch in spec.chambers[1:]:
            if not ch.within and _is_ware_chamber(ch):
                return ch
        for ch in spec.chambers[1:]:
            if _is_ware_chamber(ch):
                return ch
        return first
    try:
        return spec.chamber(chamber_name)
    except KeyError as exc:
        raise NotModelledError(str(exc)) from None


def _build_outline(spec: KilnSpec, ch: ChamberSpec) -> Outline:
    if not ch.outline:
        raise NotModelledError(f"{spec.id}.{ch.name}.outline: chamber outline is missing")
    segs: list[Line | Arc] = []
    prefix = f"{spec.id}.{ch.name}.outline"
    for seg in ch.outline:
        x0 = _finite(seg.x_from, f"{prefix}.{seg.name}.x_from")
        y0 = _finite(seg.y_from, f"{prefix}.{seg.name}.y_from")
        x1 = _finite(seg.x_to, f"{prefix}.{seg.name}.x_to")
        y1 = _finite(seg.y_to, f"{prefix}.{seg.name}.y_to")
        if seg.shape in ("line", "straight"):
            segs.append(Line((x0, y0), (x1, y1)))
        elif seg.shape == "arc":
            rad = _positive(seg.radius, f"{prefix}.{seg.name}.radius")
            chord = math.hypot(x1 - x0, y1 - y0)
            if chord < 1e-9:
                segs.append(Arc((x0, y0), rad, 0.0, 2.0 * math.pi))
                continue
            half_c = chord / 2.0
            if rad < half_c - 1e-6:
                raise NotModelledError(
                    f"{prefix}.{seg.name}: arc radius {rad:.3f} m is under half its chord"
                )
            h_sag = math.sqrt(max(rad * rad - half_c * half_c, 0.0))
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            nx, ny = -(y1 - y0) / chord, (x1 - x0) / chord
            inward = seg.bows in ("in", "left")
            sign = -1.0 if inward else 1.0
            cx, cy = mx + sign * h_sag * nx, my + sign * h_sag * ny
            a0 = math.atan2(y0 - cy, x0 - cx)
            a1 = math.atan2(y1 - cy, x1 - cx)
            sweep = -((a0 - a1) % (2.0 * math.pi)) if inward else ((a1 - a0) % (2.0 * math.pi))
            segs.append(Arc((cx, cy), rad, a0, sweep))
        else:
            raise NotModelledError(
                f"{prefix}.{seg.name}: unsupported outline segment shape {seg.shape!r}"
            )
    try:
        return Outline(tuple(segs))
    except ValueError as exc:
        raise NotModelledError(f"{prefix}: invalid outline: {exc}") from None


def _plan_dimensions(
    spec: KilnSpec, ch: ChamberSpec
) -> tuple[Literal["rectangle", "circle", "oval", "outline"], float, float, float]:
    plan = ch.plan
    if plan in ("rectangle", None):
        length = _positive(ch.length, f"{spec.id}.{ch.name}.length")
        width = _positive(ch.width, f"{spec.id}.{ch.name}.width")
        return "rectangle", length, width, length * width
    if plan == "oval":
        if ch.width is not None and ch.length is not None:
            length = _positive(ch.length, f"{spec.id}.{ch.name}.length")
            width = _positive(ch.width, f"{spec.id}.{ch.name}.width")
            return "oval", length, width, math.pi * (length / 2.0) * (width / 2.0)
        dia = _positive(ch.diameter, f"{spec.id}.{ch.name}.diameter")
        return "oval", dia, dia, math.pi * (dia / 2.0) ** 2
    if plan in ("circle", "polygon"):
        dia = _positive(ch.diameter, f"{spec.id}.{ch.name}.diameter")
        if plan == "polygon" and ch.sides is not None and ch.sides >= 3:
            r = dia / 2.0
            area = ch.sides * r * r * math.tan(math.pi / ch.sides)
        else:
            area = math.pi * (dia / 2.0) ** 2
        return "circle", dia, dia, area
    if plan == "outline":
        outline = _build_outline(spec, ch)
        x0, x1, y0, y1 = outline.bounds
        return "outline", x1 - x0, y1 - y0, outline.area
    raise NotModelledError(f"{spec.id}.{ch.name}: unsupported chamber plan {plan!r}")


def _station_average(samples: list[tuple[float | None, float]]) -> float:
    with_x = sorted((x, val) for x, val in samples if x is not None)
    if len(with_x) == len(samples) and len(with_x) >= 2 and with_x[-1][0] > with_x[0][0] + 1e-12:
        total_x = with_x[-1][0] - with_x[0][0]
        integral = sum(
            0.5 * (v0 + v1) * (x1 - x0) for (x0, v0), (x1, v1) in itertools.pairwise(with_x)
        )
        return integral / total_x
    return sum(val for _, val in samples) / len(samples)


def _station_roof_height(
    spec: KilnSpec,
    ch: ChamberSpec,
    rf: RoofSpec,
    z0: float,
    fallback_wall_h: float | None,
) -> tuple[float | None, float | None]:
    wall_samples: list[tuple[float | None, float]] = []
    rise_samples: list[tuple[float | None, float]] = []
    for st in rf.stations:
        sp_vals: list[float] = []
        for sp in st.springings:
            if sp.z is not None:
                val = _band_finite(sp.z)
                if val is None:
                    sp_vals = []
                    break
                sp_vals.append(val)
        st_wall_h = (sum(sp_vals) / len(sp_vals) - z0) if sp_vals else fallback_wall_h
        if st_wall_h is None:
            continue
        st_rise = _band_finite(st.rise)
        if st_rise is None:
            z_crown = _band_finite(st.z_crown)
            if z_crown is None:
                continue
            st_rise = z_crown - z0 - st_wall_h
        if st_wall_h < 0.0 or st_rise < 0.0:
            raise NotModelledError(
                f"{spec.id}.{ch.name}: station {st.name!r} height/rise must be non-negative "
                f"(wall_h={st_wall_h:g}, rise={st_rise:g})"
            )
        x_val = _band_finite(st.x)
        wall_samples.append((x_val, st_wall_h))
        rise_samples.append((x_val, st_rise))
    if not wall_samples:
        return None, None
    return _station_average(wall_samples), _station_average(rise_samples)


def _single_roof_height(
    spec: KilnSpec, ch: ChamberSpec, rf: RoofSpec
) -> tuple[float, str, float, str | None]:
    if rf.form is None:
        raise NotModelledError(f"{spec.id}.{rf.name}.form: roof form is not given")
    form = rf.form
    z0 = _finite(ch.z_floor, f"{spec.id}.{ch.name}.z_floor")

    if form in ("flat", "open", "floor-above"):
        h = _positive(spec.chamber_height(ch.name), f"{spec.id}.{ch.name}.height")
        return h, form, 0.0, None
    if form not in ("vault", "dome"):
        raise NotModelledError(f"{spec.id}.{rf.name}.form: unsupported roof form {form!r}")

    wall_h: float | None = None
    if ch.z_top is not None:
        wall_h = _finite(ch.z_top, f"{spec.id}.{ch.name}.z_top") - z0
    elif any(sp.z is not None for sp in rf.springings):
        sp_vals = [
            _finite(sp.z, f"{spec.id}.{rf.name}.springings.{sp.name}.z")
            for sp in rf.springings
            if sp.z is not None
        ]
        wall_h = sum(sp_vals) / len(sp_vals) - z0
    elif any(w.z_to is not None for w in ch.walls):
        w_vals = [
            _finite(w.z_to, f"{spec.id}.{ch.name}.walls.{w.name}.z_to")
            for w in ch.walls
            if w.z_to is not None
        ]
        wall_h = sum(w_vals) / len(w_vals) - z0

    rise: float | None = None
    if rf.rise is not None:
        rise = _finite(rf.rise, f"{spec.id}.{rf.name}.rise")
        if wall_h is None and rf.z_crown is not None:
            wall_h = _finite(rf.z_crown, f"{spec.id}.{rf.name}.z_crown") - z0 - rise
    elif rf.z_crown is not None and wall_h is not None:
        rise = max(_finite(rf.z_crown, f"{spec.id}.{rf.name}.z_crown") - z0 - wall_h, 0.0)

    if (wall_h is None or rise is None) and rf.stations:
        st_wall_h, st_rise = _station_roof_height(spec, ch, rf, z0, wall_h)
        if wall_h is None:
            wall_h = st_wall_h
        if rise is None:
            rise = st_rise

    if rise is None:
        raise NotModelledError(f"{spec.id}.{rf.name}.rise: roof rise is not given")
    if wall_h is None:
        raise NotModelledError(f"{spec.id}.{ch.name}: wall/springline height is not given")

    if wall_h < 0.0 or rise < 0.0:
        raise NotModelledError(
            f"{spec.id}.{ch.name}: chamber height/rise must be non-negative "
            f"(wall_h={wall_h:g}, rise={rise:g})"
        )
    spans = (rf.spans or "across") if form == "vault" else None
    return wall_h, form, rise, spans


def _roof_and_height(
    spec: KilnSpec, ch: ChamberSpec
) -> tuple[float, str, float, str | None, float, float]:
    roofs = spec.roofs_over(ch.name)
    if not roofs:
        h = _positive(spec.chamber_height(ch.name), f"{spec.id}.{ch.name}.height")
        return h, "flat", 0.0, None, 0.0, 0.0
    if len(roofs) == 1:
        rf = roofs[0]
        if rf.crosses is not None:
            raise NotModelledError(
                f"{spec.id}: crossing roof {rf.name!r} over {ch.name!r} is not supported"
            )
        wh, form, rise, spans = _single_roof_height(spec, ch, rf)
        return wh, form, rise, spans, 0.0, 0.0
    if len(roofs) == 2:
        r0, r1 = roofs
        s0, s1 = (r0.spans or "across"), (r1.spans or "across")
        linked = r0.crosses == r1.name or r1.crosses == r0.name
        if linked and r0.form == "vault" and r1.form == "vault" and {s0, s1} == {"across", "along"}:
            wh0, _, rise0, _ = _single_roof_height(spec, ch, r0)
            wh1, _, rise1, _ = _single_roof_height(spec, ch, r1)
            if s0 == "across":
                return wh0, "crossing", rise0, "across", wh1, rise1
            return wh1, "crossing", rise1, "across", wh0, rise0
    raise NotModelledError(
        f"{spec.id}: crossing or multi-part roofs over {ch.name!r} are not supported"
    )


def _arc_segment_area(span: float, rise: float) -> float:
    if rise <= 0.5 * span + 1e-12:
        r = (span * span / 4.0 + rise * rise) / (2.0 * rise)
        half_theta = math.asin(min(1.0, span / (2.0 * r)))
        return r * r * half_theta - 0.5 * span * (r - rise)
    return (2.0 / 3.0) * span * rise


def _dome_cap_volume(radius: float, rise: float) -> float:
    return (math.pi * rise / 6.0) * (3.0 * radius * radius + rise * rise)


def _vault_z(span: float, wall_h: float, rise: float, u: float) -> float:
    if rise <= 0.0:
        return wall_h
    uc = min(abs(u), span / 2.0)
    if rise <= 0.5 * span + 1e-12:
        r = (span * span / 4.0 + rise * rise) / (2.0 * rise)
        zc = wall_h + rise - r
        return zc + math.sqrt(max(0.0, r * r - uc * uc))
    a = 4.0 * rise / (span * span)
    return wall_h + rise - a * uc * uc


def _crossing_vaults_volume(
    length: float,
    width: float,
    wall_h_ac: float,
    rise_ac: float,
    wall_h_al: float,
    rise_al: float,
    n: int = 32,
) -> float:
    """Volume under ``max(z_across(y), z_along(x))`` on a rectangular plan via 2-D Simpson."""
    hx = 0.5 * length / n
    hy = 0.5 * width / n
    zx = [_vault_z(length, wall_h_al, rise_al, i * hx) for i in range(n + 1)]
    zy = [_vault_z(width, wall_h_ac, rise_ac, j * hy) for j in range(n + 1)]
    total = 0.0
    for i in range(n + 1):
        wx = 1.0 if i in (0, n) else (4.0 if i % 2 else 2.0)
        z_al = zx[i]
        row = 0.0
        for j in range(n + 1):
            wy = 1.0 if j in (0, n) else (4.0 if j % 2 else 2.0)
            row += wy * max(zy[j], z_al)
        total += wx * row
    return 4.0 * (hx / 3.0) * (hy / 3.0) * total


def _chamber_geometry(spec: KilnSpec, ch: ChamberSpec) -> _ChamberGeom:
    plan_kind, length, width, plan_area = _plan_dimensions(spec, ch)
    wall_h, roof_form, roof_rise, roof_spans, cross_wall_h, cross_rise = _roof_and_height(spec, ch)
    if roof_form == "crossing":
        if plan_kind != "rectangle":
            raise NotModelledError(
                f"{spec.id}.{ch.name}: crossing vaults require a rectangle plan, got {plan_kind!r}"
            )
        vol = _crossing_vaults_volume(length, width, wall_h, roof_rise, cross_wall_h, cross_rise)
    elif roof_form == "vault" and roof_rise > 0.0:
        span = width if roof_spans != "along" else length
        run_len = length if roof_spans != "along" else width
        vol = plan_area * wall_h + _arc_segment_area(span, roof_rise) * run_len
    elif roof_form == "dome" and roof_rise > 0.0:
        vol = plan_area * wall_h + _dome_cap_volume(min(length, width) / 2.0, roof_rise)
    else:
        vol = plan_area * wall_h
    return _ChamberGeom(
        plan_kind=plan_kind,
        length=length,
        width=width,
        plan_area=plan_area,
        wall_h=wall_h,
        roof_form=roof_form,
        roof_rise=roof_rise,
        roof_spans=roof_spans,
        volume=vol,
        cross_wall_h=cross_wall_h,
        cross_rise=cross_rise,
    )


def _roof_z(geom: _ChamberGeom, x: float, y: float) -> float:
    if geom.roof_form == "vault":
        span = geom.width if geom.roof_spans != "along" else geom.length
        u = y if geom.roof_spans != "along" else x
        return _vault_z(span, geom.wall_h, geom.roof_rise, u)
    if geom.roof_form == "crossing":
        return max(
            _vault_z(geom.width, geom.wall_h, geom.roof_rise, y),
            _vault_z(geom.length, geom.cross_wall_h, geom.cross_rise, x),
        )
    # dome
    r_base = min(geom.length, geom.width) / 2.0
    rho = math.hypot(x, y)
    if rho >= r_base:
        return geom.wall_h
    rise = geom.roof_rise
    r_sph = (r_base * r_base + rise * rise) / (2.0 * rise)
    zc = geom.wall_h + rise - r_sph
    return zc + math.sqrt(max(0.0, r_sph * r_sph - rho * rho))


def _pushed_roof_min(geom: _ChamberGeom, ax: float, ay: float, push: float) -> float:
    """Minimum roof height over the box corners and edge midpoints pushed out by ``push``."""
    zs: list[float] = []
    for sx in (-1.0, 0.0, 1.0):
        for sy in (-1.0, 0.0, 1.0):
            if sx == 0.0 and sy == 0.0:
                continue
            norm = math.hypot(sx, sy)
            px = sx * ax + push * sx / norm
            py = sy * ay + push * sy / norm
            zs.append(_roof_z(geom, px, py))
    return min(zs)


def _envelope(spec: KilnSpec, geom: _ChamberGeom, *, wide: bool) -> Envelope:
    space = COMBUSTION_SPACE[0 if wide else 1]
    z0 = UNDER_SHELF
    updraft = (
        spec.firing is None
        or not spec.firing.draft_kinds
        or any(d in UPDRAFT for d in spec.firing.draft_kinds)
    )
    if geom.plan_kind == "rectangle":
        ax_base = geom.length / 2.0 - space
        ay_base = geom.width / 2.0 - space
    else:
        ax_base = (geom.length / 2.0 - space) / math.sqrt(2.0)
        ay_base = (geom.width / 2.0 - space) / math.sqrt(2.0)

    if ax_base <= 0.0 or ay_base <= 0.0:
        raise NotModelledError(
            f"{spec.id}: chamber plan ({geom.length:.3f} × {geom.width:.3f} m) is too small "
            f"for {space / IN:g} in combustion clearances"
        )

    scales = sorted(
        {(a, b) for s in SCALES for a, b in ((s, 1.0), (1.0, s), (s, s))},
        reverse=True,
    )
    flat_top = geom.roof_form in ("flat", "open", "floor-above") or (
        geom.roof_rise <= 0.0 and geom.cross_rise <= 0.0
    )
    best: tuple[float, float, float, float, str] | None = None
    for sx, sy in scales:
        ax, ay = sx * ax_base, sy * ay_base
        if flat_top:
            top = geom.wall_h - space
            top_how = f"up to {space / IN:g} in under the {geom.roof_form} roof"
        elif updraft and geom.wall_h > z0 + MIN_HEIGHT:
            top = geom.wall_h
            top_how = "to the springline (Olsen p.74)"
        else:
            top = _pushed_roof_min(geom, ax, ay, space) - space
            top_how = f"up to the roof less {space / IN:g} in"
        height = top - z0
        vol = 4.0 * ax * ay * height
        if height >= MIN_HEIGHT and (best is None or vol > best[0] * (1.0 + 1e-9)):
            best = (vol, ax, ay, top, top_how)

    if best is None:
        max_h = (
            max(geom.wall_h + geom.roof_rise, geom.cross_wall_h + geom.cross_rise)
            if geom.roof_form == "crossing"
            else (geom.wall_h + geom.roof_rise)
        )
        raise NotModelledError(
            f"{spec.id}: no setting envelope fits inside chamber height "
            f"({max_h:.3f} m) with {space / IN:g} in clearances"
        )

    _, ax, ay, z1, top_how = best
    plan_how = (
        f"inscribed box inside {geom.plan_kind} plan less {space / IN:g} in clearance"
        if geom.plan_kind != "rectangle"
        else f"chamber inset {space / IN:g} in around sides"
    )
    how = f"{plan_how}, {z0 / IN:g} in off floor, {top_how}"
    return Envelope((-ax, -ay, z0), (ax, ay, z1), how)


def _printed_ware(spec: KilnSpec, chamber_name: str) -> Band | None:
    if spec.firing is None:
        return None
    for st in spec.firing.settings:
        if st.mass is None:
            continue
        if not (math.isfinite(st.mass.lo) and math.isfinite(st.mass.hi)):
            continue
        if st.chamber == chamber_name or (st.chamber is None and len(spec.chambers) == 1):
            return st.mass
    return None


def _mass_band(spec: KilnSpec, ch: ChamberSpec, geom: _ChamberGeom, env: Envelope) -> MassBand:
    printed = _printed_ware(spec, ch.name)
    if printed is not None:
        ware = (float(printed.lo), float(printed.hi))
        ware_nom = float(printed.point)
        ware_how = f"printed ware {ware[0]:,.0f}–{ware[1]:,.0f} kg (design firing.settings)"
    else:
        ware = (WARE_DENSITY[0] * geom.volume, WARE_DENSITY[1] * geom.volume)
        ware_nom = 0.5 * sum(ware)
        ware_how = (
            f"ware {WARE_DENSITY[0]:g}–{WARE_DENSITY[1]:g} kg/m³ × {geom.volume:.3f} m³ chamber"
        )

    most_layers = max(1, math.floor(env.height / LAYER_PITCH + 1e-9))
    shelves = (
        env.plan * kg_per_m2(SHELF_LB[0]),
        most_layers * env.plan * kg_per_m2(SHELF_LB[1]),
    )
    how = (
        f"{ware_how}; 1–{most_layers} shelf layers over {env.plan:.3f} m² at "
        f"{SHELF_LB[0]:g}–{SHELF_LB[1]:g} lb per 12 × 24 in shelf "
        f"({SHELF_THICKNESS[0] / IN:g}–{SHELF_THICKNESS[1] / IN:g} in thick)"
    )
    return MassBand(ware, shelves, how, (1, most_layers), ware_nominal=ware_nom)


def _build_chamber_load(spec: KilnSpec, ch: ChamberSpec, *, end: End, wide: bool) -> Load:
    geom = _chamber_geometry(spec, ch)
    env = _envelope(spec, geom, wide=wide)
    mb = _mass_band(spec, ch, geom, env)
    if end == "least":
        kg = mb.low
        eps = EMISSIVITY[0]
        gap = SETTING_GAP[1]
    elif end == "nominal":
        kg = mb.mid
        eps = EMISSIVITY_NOMINAL
        gap = SETTING_GAP[1]
    else:
        kg = mb.high
        eps = EMISSIVITY[1]
        gap = SETTING_GAP[0]

    steps = (
        Step(
            name="Setting envelope",
            value=(
                f"{env.hi[0] - env.lo[0]:.3f} × {env.hi[1] - env.lo[1]:.3f} × {env.height:.3f} m "
                f"(plan {env.plan:.3f} m², z {env.lo[2]:.3f}–{env.hi[2]:.3f} m)"
            ),
            formula=(
                "chamber inset by combustion clearance; z0 = 2.5 in; "
                "top at springline or roof − clearance"
            ),
            inputs={"how": env.how, "chamber volume": f"{geom.volume:.3f} m³"},
            reference=CLEARANCE_SOURCE,
        ),
        Step(
            name="Ware mass band",
            value=f"{mb.ware[0]:,.1f}–{mb.ware[1]:,.1f} kg",
            formula="ware density × fired chamber volume (or printed firing.settings mass)",
            inputs={"density band": f"{WARE_DENSITY[0]:g}–{WARE_DENSITY[1]:g} kg/m³"},
            reference=WARE_SOURCE,
        ),
        Step(
            name="Kiln furniture (shelves)",
            value=(
                f"{mb.shelves[0]:,.1f}–{mb.shelves[1]:,.1f} kg "
                f"({mb.layers[0]}–{mb.layers[1]} layers)"
            ),
            formula="layers × plan area × areal shelf mass",
            inputs={
                "shelf mass": f"{kg_per_m2(SHELF_LB[0]):.2f}–{kg_per_m2(SHELF_LB[1]):.2f} kg/m²",
                "thickness": f"{SHELF_THICKNESS[0] / IN:g}–{SHELF_THICKNESS[1] / IN:g} in",
                "layer pitch": f"{LAYER_PITCH / IN:g} in",
            },
            reference=f"{SHELF_SOURCE}; {LAYER_SOURCE}",
        ),
        Step(
            name="Total setting load",
            value=f"{kg:,.1f} kg at {end!r} (band {mb.low:,.1f}–{mb.high:,.1f} kg); ε {eps:.2f}",
            inputs={"ware gap": f"{gap * 1000:.0f} mm"},
            reference=EMISSIVITY_SOURCE,
            note=SETTING_GAP_NOTE,
        ),
    )
    reference = (
        f"{spec.id}.{ch.name} setting at {end!r}, {mb.low:,.0f}–{mb.high:,.0f} kg "
        f"({mb.how}; {WARE_SOURCE}; {SHELF_SOURCE}); {env.how} ({CLEARANCE_SOURCE}); "
        f"ε {eps:.2f} ({EMISSIVITY_SOURCE})"
    )
    return Load(
        mass=kg,
        lo=env.lo,
        hi=env.hi,
        emissivity=eps,
        reference=reference,
        gap=gap,
        steps=steps,
    )


def _validate_end(end: str) -> None:
    if end not in ("least", "nominal", "most"):
        raise OutOfRangeError(f"end must be 'least', 'nominal', or 'most', got {end!r}")


def load_from_spec(
    spec: KilnSpec,
    *,
    end: End = "nominal",
    chamber_name: str | None = None,
    wide: bool = True,
) -> Load:
    """Build a sourced setting ``Load`` for one chamber of ``spec`` at the band's ``end``."""
    _validate_end(end)
    ch = _select_chamber(spec, chamber_name)
    return _build_chamber_load(spec, ch, end=end, wide=wide)


def loads_from_spec(
    spec: KilnSpec,
    *,
    end: End = "nominal",
    wide: bool = True,
) -> tuple[Load, ...]:
    """Build sourced setting ``Load`` objects for every chamber in ``spec``."""
    _validate_end(end)
    if not spec.chambers:
        raise NotModelledError(f"{spec.id}: spec defines no chambers")
    return tuple(_build_chamber_load(spec, ch, end=end, wide=wide) for ch in spec.chambers)


__all__ = [
    "CLEARANCE_SOURCE",
    "COMBUSTION_SPACE",
    "EMISSIVITY",
    "EMISSIVITY_NOMINAL",
    "EMISSIVITY_SOURCE",
    "IN",
    "LAYER_PITCH",
    "LAYER_SOURCE",
    "MIN_HEIGHT",
    "SCALES",
    "SETTING_GAP",
    "SETTING_GAP_NOTE",
    "SHELF_1IN_LB",
    "SHELF_LB",
    "SHELF_SOURCE",
    "SHELF_SQ_IN",
    "SHELF_THICKNESS",
    "UNDER_SHELF",
    "UPDRAFT",
    "WARE_DENSITY",
    "WARE_SOURCE",
    "End",
    "Envelope",
    "Load",
    "MassBand",
    "kg_per_m2",
    "load_from_spec",
    "loads_from_spec",
]
