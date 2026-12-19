"""Vertically stratified single-chamber gas zones from ``KilnSpec`` (``02-plan.md`` Item 5).

Splits a single chamber's height ``0 .. z_max`` into ``levels >= 2`` stacked gas tiers in flow
order (bottom -> top for updraft, top -> bottom for downdraft) while keeping one closed Monte Carlo
radiation cavity across the whole chamber. Per-tier perimeter wall ``Face``s and ``Setting``s
couple convectively to their own gas tier while radiating across every tier in the enclosure.

Never imports ``kilndesigner.model`` or ``designfile`` (ADR 0017 / ADR 0018).
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import gas, gasrad, rays
from kilndesigner.v2.heat import sources as src
from kilndesigner.v2.heat.firing import Firing
from kilndesigner.v2.heat.from_spec import (
    BIG_REGION,
    ChamberGeometry,
    Emissivity,
    HeatNotModelledError,
    Load,
    Tri,
    Wood,
    _arch_profile,  # pyright: ignore[reportPrivateUsage]
    _chamber,  # pyright: ignore[reportPrivateUsage]
    _emissivity_line,  # pyright: ignore[reportPrivateUsage]
    _face_linings,  # pyright: ignore[reportPrivateUsage]
    _face_outside_area,  # pyright: ignore[reportPrivateUsage]
    _grey,  # pyright: ignore[reportPrivateUsage]
    _hydraulic,  # pyright: ignore[reportPrivateUsage]
    _partial_lid_spec,  # pyright: ignore[reportPrivateUsage]
    _point,  # pyright: ignore[reportPrivateUsage]
    _quad,  # pyright: ignore[reportPrivateUsage]
    _roof_for_chamber,  # pyright: ignore[reportPrivateUsage]
    _still_air_surface,  # pyright: ignore[reportPrivateUsage]
    ambient_from_spec,
    draft_path_from_spec,
    elements_from_spec,
    firing_time_from_spec,
    fuel_from_spec,
    geometry_summary_from_spec,
    rated_fuel_from_spec,
    shell_emissivity_from_spec,
    wall_layers_from_spec,
)
from kilndesigner.v2.heat.ground import DRY, Ground, Soil, buried_fraction, ground
from kilndesigner.v2.heat.partial_lid import partial_lid
from kilndesigner.v2.heat.walls import CellWall, Outside, earth_wall, linear_area
from kilndesigner.v2.heat.zone import (
    CONVECTION,
    CONVECTION_NOTE,
    Face,
    Flow,
    Gas,
    Opening,
    Setting,
    ZoneModel,
    fired_clay,
)
from kilndesigner.v2.spec import ChamberSpec, KilnSpec, LiningSpec, RoofSpec
from kilndesigner.working import Step


@dataclass(frozen=True)
class VerticalSpread:
    """Bottom vs top setting temperatures (K) and spread across a stacked firing."""

    t_bottom_k: float
    t_top_k: float
    delta_k: float
    peak_delta_k: float
    levels: int
    steps: tuple[Step, ...] = field(default=())


def top_bottom_spread(firing: Firing) -> VerticalSpread:
    """Extract bottom vs top setting temperatures and peak vertical spread from a ``Firing``."""
    ts = np.asarray(firing.t_settings, dtype=float)
    if ts.ndim != 2 or ts.shape[0] == 0 or ts.shape[1] < 2:
        raise HeatNotModelledError(
            "top_bottom_spread requires a firing with at least 2 vertical setting tiers"
        )
    levels = int(ts.shape[1])
    if (
        len(firing.gas) == levels
        and 0 <= firing.main < levels
        and "top" in firing.gas[firing.main].lower()
        and "bottom" in firing.gas[-1].lower()
    ):
        t_top_series = ts[:, 0]
        t_bottom_series = ts[:, -1]
    else:
        t_bottom_series = ts[:, 0]
        t_top_series = ts[:, -1]

    t_bottom_k = float(t_bottom_series[-1])
    t_top_k = float(t_top_series[-1])
    delta_k = t_top_k - t_bottom_k
    peak_delta_k = float(np.max(np.abs(t_top_series - t_bottom_series)))
    step = Step(
        name="Top-to-bottom setting spread",
        value=f"ΔT_end = {delta_k:+.1f} K (peak |ΔT| = {peak_delta_k:.1f} K across {levels} tiers)",
        formula="ΔT = T_top − T_bottom",
        inputs={
            "bottom end": f"{t_bottom_k - 273.15:.1f} °C ({t_bottom_k:.1f} K)",
            "top end": f"{t_top_k - 273.15:.1f} °C ({t_top_k:.1f} K)",
            "tiers": str(levels),
        },
        reference="02-plan.md Item 5; vertically stacked well-stirred gas tiers",
    )
    return VerticalSpread(
        t_bottom_k=t_bottom_k,
        t_top_k=t_top_k,
        delta_k=delta_k,
        peak_delta_k=peak_delta_k,
        levels=levels,
        steps=(step,),
    )


def _tier_label(tier_idx: int, levels: int) -> str:
    if tier_idx == 0:
        return "tier 1 (bottom)"
    if tier_idx == levels - 1:
        return f"tier {levels} (top)"
    return f"tier {tier_idx + 1}"


def _setting_label(tier_idx: int, levels: int) -> str:
    if tier_idx == 0:
        return "setting 1 (bottom)"
    if tier_idx == levels - 1:
        return f"setting {levels} (top)"
    return f"setting {tier_idx + 1}"


def _box_stacked_zones(
    geom: ChamberGeometry,
    z_cuts: list[float],
    cover_share: float | None,
) -> tuple[list[rays.Zone], list[tuple[str, str, int, float, float]]]:
    """Build watertight per-tier wall/floor/roof ``rays.Zone``s for a rectangular chamber."""
    levels = len(z_cuts) - 1
    hx, hy, h = 0.5 * geom.length, 0.5 * geom.width, geom.height
    zones: list[rays.Zone] = []
    # (surface_name, base_face, tier_idx, z_lo, z_hi)
    meta: list[tuple[str, str, int, float, float]] = []

    floor = _quad((-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0))
    zones.append(rays.Zone("floor", np.asarray(floor, dtype=np.float64)))
    meta.append(("floor", "floor", 0, 0.0, 0.0))

    top_tris: dict[str, list[Tri]] = {
        "left": [],
        "right": [],
        "front": [],
        "back": [],
    }
    extra_top: list[tuple[str, str, list[Tri]]] = []

    if geom.roof_form == "open" and cover_share is not None:
        if cover_share >= 1.0 - 1e-12:
            extra_top.append(
                (
                    "shard cover",
                    "shard cover",
                    _quad((-hx, -hy, h), (-hx, hy, h), (hx, hy, h), (hx, -hy, h)),
                )
            )
        else:
            x_split = -hx + cover_share * geom.length
            extra_top.append(
                (
                    "shard cover",
                    "shard cover",
                    _quad((-hx, -hy, h), (-hx, hy, h), (x_split, hy, h), (x_split, -hy, h)),
                )
            )
            extra_top.append(
                (
                    "exhaust port",
                    "exhaust port",
                    _quad((x_split, -hy, h), (x_split, hy, h), (hx, hy, h), (hx, -hy, h)),
                )
            )
    elif geom.roof_form == "vault" and geom.roof_rise > 0.0:
        roof_tris: list[Tri] = []
        if geom.roof_spans == "along":
            arc = _arch_profile(geom.length, h, geom.roof_rise)
            for (x0, z0), (x1, z1) in itertools.pairwise(arc):
                roof_tris.extend(_quad((x0, -hy, z0), (x0, hy, z0), (x1, hy, z1), (x1, -hy, z1)))
                top_tris["left"].append([(0.0, hy, h), (x1, hy, z1), (x0, hy, z0)])
                top_tris["right"].append([(0.0, -hy, h), (x0, -hy, z0), (x1, -hy, z1)])
        else:
            arc = _arch_profile(geom.width, h, geom.roof_rise)
            for (y0, z0), (y1, z1) in itertools.pairwise(arc):
                roof_tris.extend(_quad((-hx, y0, z0), (-hx, y1, z1), (hx, y1, z1), (hx, y0, z0)))
                top_tris["front"].append([(-hx, 0.0, h), (-hx, y1, z1), (-hx, y0, z0)])
                top_tris["back"].append([(hx, 0.0, h), (hx, y0, z0), (hx, y1, z1)])
        extra_top.append(("roof", "roof", roof_tris))
    else:
        roof_name = "open top" if geom.roof_form == "open" else "roof"
        extra_top.append(
            (
                roof_name,
                roof_name,
                _quad((-hx, -hy, h), (-hx, hy, h), (hx, hy, h), (hx, -hy, h)),
            )
        )

    for t in range(levels):
        z0 = z_cuts[t]
        z1 = h if t == levels - 1 else z_cuts[t + 1]
        wall_tris: dict[str, list[Tri]] = {
            "left": _quad((-hx, hy, z0), (hx, hy, z0), (hx, hy, z1), (-hx, hy, z1)),
            "right": _quad((-hx, -hy, z0), (-hx, -hy, z1), (hx, -hy, z1), (hx, -hy, z0)),
            "front": _quad((-hx, -hy, z0), (-hx, hy, z0), (-hx, hy, z1), (-hx, -hy, z1)),
            "back": _quad((hx, -hy, z0), (hx, -hy, z1), (hx, hy, z1), (hx, hy, z0)),
        }
        if t == levels - 1:
            for side in ("left", "right", "front", "back"):
                wall_tris[side].extend(top_tris[side])
        for side in ("left", "right", "front", "back"):
            sname = f"{side} {t + 1}"
            zones.append(rays.Zone(sname, np.asarray(wall_tris[side], dtype=np.float64)))
            meta.append((sname, side, t, z0, z1))

    for sname, base_face, tris in extra_top:
        zones.append(rays.Zone(sname, np.asarray(tris, dtype=np.float64)))
        meta.append((sname, base_face, levels - 1, h, geom.height + geom.roof_rise))

    return zones, meta


def _cylinder_stacked_zones(
    geom: ChamberGeometry,
    z_cuts: list[float],
    cover_share: float | None,
) -> tuple[list[rays.Zone], list[tuple[str, str, int, float, float]]]:
    """Build watertight per-tier wall/floor/roof ``rays.Zone``s for a cylindrical chamber."""
    assert geom.diameter is not None
    levels = len(z_cuts) - 1
    n_circ = geom.sides if (geom.plan == "polygon" and geom.sides and geom.sides >= 3) else 36
    r = geom.diameter / 2.0
    if geom.plan == "polygon" and geom.sides and geom.sides >= 3:
        r = r / math.cos(math.pi / n_circ)
    h = geom.height
    angles = np.linspace(0.0, 2.0 * math.pi, n_circ + 1)
    ring_xy = [(r * math.cos(float(a)), r * math.sin(float(a))) for a in angles]

    floor: list[Tri] = [
        [(0.0, 0.0, 0.0), (x0, y0, 0.0), (x1, y1, 0.0)]
        for (x0, y0), (x1, y1) in itertools.pairwise(ring_xy)
    ]
    zones: list[rays.Zone] = [rays.Zone("floor", np.asarray(floor, dtype=np.float64))]
    meta: list[tuple[str, str, int, float, float]] = [("floor", "floor", 0, 0.0, 0.0)]

    for t in range(levels):
        z0 = z_cuts[t]
        z1 = h if t == levels - 1 else z_cuts[t + 1]
        wall: list[Tri] = []
        for (x0, y0), (x1, y1) in itertools.pairwise(ring_xy):
            wall.extend(_quad((x0, y0, z0), (x0, y0, z1), (x1, y1, z1), (x1, y1, z0)))
        wname = f"wall {t + 1}"
        zones.append(rays.Zone(wname, np.asarray(wall, dtype=np.float64)))
        meta.append((wname, "wall", t, z0, z1))

    if geom.roof_form == "open" and cover_share is not None:
        if cover_share >= 1.0 - 1e-12:
            cov_tris: list[Tri] = [
                [(0.0, 0.0, h), (x1, y1, h), (x0, y0, h)]
                for (x0, y0), (x1, y1) in itertools.pairwise(ring_xy)
            ]
            zones.append(rays.Zone("shard cover", np.asarray(cov_tris, dtype=np.float64)))
            meta.append(("shard cover", "shard cover", levels - 1, h, h))
        else:
            scale_in = math.sqrt(1.0 - cover_share)
            ring_in = [(x * scale_in, y * scale_in) for x, y in ring_xy]
            exh_tris: list[Tri] = [
                [(0.0, 0.0, h), (x1, y1, h), (x0, y0, h)]
                for (x0, y0), (x1, y1) in itertools.pairwise(ring_in)
            ]
            cov_tris = []
            for (x0_i, y0_i), (x1_i, y1_i), (x0_o, y0_o), (x1_o, y1_o) in zip(
                ring_in[:-1], ring_in[1:], ring_xy[:-1], ring_xy[1:], strict=True
            ):
                cov_tris.extend(
                    _quad((x0_i, y0_i, h), (x1_i, y1_i, h), (x1_o, y1_o, h), (x0_o, y0_o, h))
                )
            zones.append(rays.Zone("shard cover", np.asarray(cov_tris, dtype=np.float64)))
            zones.append(rays.Zone("exhaust port", np.asarray(exh_tris, dtype=np.float64)))
            meta.append(("shard cover", "shard cover", levels - 1, h, h))
            meta.append(("exhaust port", "exhaust port", levels - 1, h, h))
    elif geom.roof_form == "dome" and geom.roof_rise > 0.0:
        r_base = geom.diameter / 2.0
        rise = geom.roof_rise
        r_sph = (r_base * r_base + rise * rise) / (2.0 * rise)
        zc = h + rise - r_sph
        phi_max = math.asin(min(1.0, r_base / r_sph))
        n_rings = 12
        phis = np.linspace(phi_max, 0.0, n_rings + 1)
        rings: list[list[tuple[float, float, float]]] = []
        for idx, phi in enumerate(phis):
            if idx == 0:
                rings.append([(x, y, h) for x, y in ring_xy])
            elif idx == n_rings:
                rings.append([(0.0, 0.0, h + rise)])
            else:
                rad = r_sph * math.sin(float(phi))
                zp = zc + r_sph * math.cos(float(phi))
                rings.append(
                    [(rad * math.cos(float(a)), rad * math.sin(float(a)), zp) for a in angles]
                )
        roof: list[Tri] = []
        for r0, r1 in itertools.pairwise(rings[:-1]):
            for k in range(n_circ):
                roof.extend(_quad(r0[k], r1[k], r1[k + 1], r0[k + 1]))
        apex = rings[-1][0]
        top_ring = rings[-2]
        for k in range(n_circ):
            roof.append([top_ring[k], apex, top_ring[k + 1]])
        zones.append(rays.Zone("roof", np.asarray(roof, dtype=np.float64)))
        meta.append(("roof", "roof", levels - 1, h, h + rise))
    else:
        roof_flat: list[Tri] = [
            [(0.0, 0.0, h), (x1, y1, h), (x0, y0, h)]
            for (x0, y0), (x1, y1) in itertools.pairwise(ring_xy)
        ]
        roof_name = "open top" if geom.roof_form == "open" else "roof"
        zones.append(rays.Zone(roof_name, np.asarray(roof_flat, dtype=np.float64)))
        meta.append((roof_name, roof_name, levels - 1, h, h))

    return zones, meta


def _split_settings(
    spec: KilnSpec,
    geom: ChamberGeometry,
    load: Load,
    z_cuts: list[float],
    tier_to_gas: list[int],
) -> tuple[list[Setting], list[rays.Zone], float]:
    """Validate ``load`` and partition it vertically into ``len(z_cuts) - 1`` tier settings."""
    levels = len(z_cuts) - 1
    lo = tuple(float(v) for v in load.lo)
    hi = tuple(float(v) for v in load.hi)
    if len(lo) != 3 or len(hi) != 3 or any(hi[i] <= lo[i] for i in range(3)):
        raise HeatNotModelledError(f"{spec.id}: load envelope must satisfy hi > lo in all 3 axes")
    hx, hy = 0.5 * geom.length, 0.5 * geom.width
    z_max = z_cuts[-1]
    if (
        lo[0] < -hx - 1e-9
        or hi[0] > hx + 1e-9
        or lo[1] < -hy - 1e-9
        or hi[1] > hy + 1e-9
        or lo[2] < -1e-9
        or hi[2] > z_max + 1e-9
    ):
        raise HeatNotModelledError(f"{spec.id}: load envelope {lo}..{hi} lies outside chamber")

    overlaps = [max(0.0, min(hi[2], z_cuts[t + 1]) - max(lo[2], z_cuts[t])) for t in range(levels)]
    min_ov = min(overlaps)
    if min_ov <= 1e-4:
        raise HeatNotModelledError(
            f"{spec.id}: load z-span [{lo[2]:.3f}, {hi[2]:.3f}] does not reach all {levels} tiers"
        )

    total_ov = sum(overlaps)
    sep = min(1e-3, 0.05 * min_ov)
    gap = float(getattr(load, "gap", src.SETTING_GAP[1]))
    hc = fired_clay()
    settings: list[Setting] = []
    boxes: list[rays.Zone] = []
    vol = 0.0

    for t in range(levels):
        raw_lo = max(lo[2], z_cuts[t])
        raw_hi = min(hi[2], z_cuts[t + 1])
        box_lo = raw_lo + 0.5 * sep if t > 0 and raw_lo <= z_cuts[t] + 0.5 * sep else raw_lo
        box_hi = (
            raw_hi - 0.5 * sep if t < levels - 1 and raw_hi >= z_cuts[t + 1] - 0.5 * sep else raw_hi
        )
        s_lo = (lo[0], lo[1], box_lo)
        s_hi = (hi[0], hi[1], box_hi)
        s_name = _setting_label(t, levels)
        mass_t = float(load.mass) * (overlaps[t] / total_ov)
        settings.append(
            Setting(
                mass=mass_t,
                emissivity=float(load.emissivity),
                lo=s_lo,
                hi=s_hi,
                heat_capacity=hc,
                reference=str(load.reference),
                name=s_name,
                zone=tier_to_gas[t],
                gap=gap,
            )
        )
        boxes.append(rays.box_zone(s_name, s_lo, s_hi))
        vol += rays.box_volume(s_lo, s_hi)

    return settings, boxes, vol


def _tier_earth_backing(
    spec: KilnSpec,
    ch: ChamberSpec,
    base_face: str,
    linings: tuple[LiningSpec, ...],
    z_lo: float,
    z_hi: float,
) -> tuple[LiningSpec, float, float] | None:
    earth_lin = next(
        (
            lin
            for lin in linings
            if lin.backing_by and lin.backing_by.lower() in {"earth", "ground", "hillside", "soil"}
        ),
        None,
    )
    if earth_lin is None:
        return None
    dur = firing_time_from_spec(spec)
    if dur is None or dur <= 0.0:
        raise HeatNotModelledError(
            f"{spec.id}.{ch.name}.{base_face}: earth-backed wall requires positive firing duration"
        )
    if (
        base_face not in ("floor", "roof")
        and earth_lin.z_from is not None
        and earth_lin.z_to is not None
        and ch.z_floor is not None
        and z_hi > z_lo
    ):
        z0 = _point(ch.z_floor, f"{spec.id}.{ch.name}.z_floor")
        zf = _point(earth_lin.z_from, f"{spec.id}.{ch.name}.{earth_lin.name}.z_from")
        zt = _point(earth_lin.z_to, f"{spec.id}.{ch.name}.{earth_lin.name}.z_to")
        buried_h = max(0.0, min(zt, z0 + z_hi) - max(zf, z0 + z_lo))
        share = buried_fraction(buried_h, z_hi - z_lo)
    else:
        share = 1.0
    return earth_lin, share, dur


def _build_tier_surface(
    spec: KilnSpec,
    ch: ChamberSpec,
    rf: RoofSpec,
    geom: ChamberGeometry,
    surf_name: str,
    base_face: str,
    z_lo: float,
    z_hi: float,
    area_map: dict[str, float],
    *,
    zone_idx: int,
    t_room: float,
    ground_soil: Soil,
    emissivity: Emissivity,
    under_firebox: bool,
    faces: list[Face],
    openings: list[Opening],
    extra_steps: list[Step],
) -> Ground | None:
    if base_face == "open top":
        openings.append(Opening(surf_name, "room"))
        return None
    if base_face == "exhaust port":
        return None
    if base_face == "shard cover":
        lid_info = _partial_lid_spec(spec, rf)
        assert lid_info is not None
        share, thickness, custom_layer = lid_info
        open_area = area_map[surf_name] + area_map.get("exhaust port", 0.0)
        lid = partial_lid(
            open_area,
            share,
            thickness,
            t_ambient=t_room,
            layer=custom_layer,
            zone=zone_idx,
            wall_name=surf_name,
            exhaust_name="exhaust port",
        )
        faces.append(lid.face)
        if "exhaust port" in area_map:
            openings.append(lid.exhaust)
        extra_steps.extend(lid.steps)
        return None

    a_in = area_map[surf_name]
    linings = _face_linings(spec, ch, rf, base_face)
    earth_info = _tier_earth_backing(spec, ch, base_face, linings, z_lo, z_hi)
    if earth_info is not None:
        earth_lin, buried_share, dur = earth_info
        layers = wall_layers_from_spec(earth_lin, spec=spec)
        t = sum(x.thickness for x in layers)
        a_out = _face_outside_area(geom, base_face, a_in, t)
        part_name = rf.name if (base_face == "roof" and spec.shells_covering(rf.name)) else ch.name
        eps_out = shell_emissivity_from_spec(spec, part_name)
        air_surf: StillAirSurface | None = (
            _still_air_surface(geom, base_face, t, eps_out) if buried_share < 1.0 else None
        )
        wall = earth_wall(
            surf_name,
            layers,
            linear_area(a_in, a_out, t),
            duration=dur,
            buried_share=buried_share,
            soil=ground_soil,
            air_surface=air_surf,
            t_ambient=t_room,
            earth_area=a_out,
        )
        faces.append(Face(surf_name, wall, _emissivity_line(layers[0].name, emissivity), zone_idx))
        extra_steps.extend(wall.steps)
        return None

    layers = wall_layers_from_spec(linings[0], spec=spec)
    t = sum(x.thickness for x in layers)
    a_out = _face_outside_area(geom, base_face, a_in, t)
    soil: Ground | None = None
    if base_face == "floor" and geom.on_ground:
        soil = ground(a_out, ground_soil, max(8.0, 4.0 * math.sqrt(a_out / math.pi)))
        outside = Outside("ground", None, t_room)
    elif base_face == "floor" and under_firebox:
        outside = Outside("adiabatic", None, t_room)
    else:
        part_name = rf.name if (base_face == "roof" and spec.shells_covering(rf.name)) else ch.name
        eps_out = shell_emissivity_from_spec(spec, part_name)
        outside = Outside("air", _still_air_surface(geom, base_face, t, eps_out), t_room)
    wall = CellWall(surf_name, layers, linear_area(a_in, a_out, t), outside)
    faces.append(Face(surf_name, wall, _emissivity_line(layers[0].name, emissivity), zone_idx))
    return soil


def stacked_model_from_spec(
    spec: KilnSpec,
    load: Load,
    *,
    levels: int = 2,
    flow_direction: Literal["up", "down"] = "down",
    air_ratio: float = 1.1,
    wood: Wood | gas.Fuel | None = None,
    wsgg: Literal["bordbar2014", "dorigon2013", "transparent"] = "bordbar2014",
    n_rays: int = 4_000,
    seed: int = 20261110,
    ground_soil: Soil = DRY,
    emissivity: Emissivity = "nominal",
) -> ZoneModel:
    """Build a vertically stratified multi-tier single-chamber ``ZoneModel`` from ``KilnSpec``."""
    if levels < 2:
        raise HeatNotModelledError(f"{spec.id}: stacked zones require levels >= 2, got {levels}")
    if flow_direction not in ("up", "down"):
        raise HeatNotModelledError(
            f"{spec.id}: unsupported flow_direction {flow_direction!r} (expected 'up' or 'down')"
        )
    if len(spec.chambers) != 1:
        raise HeatNotModelledError(
            f"{spec.id}: stacked_model_from_spec supports single-chamber kilns, "
            f"got {len(spec.chambers)}"
        )

    ch = _chamber(spec)
    rf = _roof_for_chamber(spec, ch)
    geom = geometry_summary_from_spec(spec, ch.name)
    if geom.plan == "rectangle" and geom.roof_form == "dome":
        raise HeatNotModelledError(
            f"{spec.id}.{ch.name}: rectangular chamber with dome roof is not built in "
            "stacked cavity"
        )

    z_max = geom.height + geom.roof_rise
    if z_max <= 0.0:
        raise HeatNotModelledError(f"{spec.id}.{ch.name}: chamber vertical height must be > 0")
    z_cuts = [z_max * k / levels for k in range(levels + 1)]
    if geom.roof_rise > 0.0 and z_cuts[-2] >= geom.height - 1e-6:
        raise HeatNotModelledError(
            f"{spec.id}.{ch.name}: {levels} vertical tiers cut through curved {geom.roof_form} "
            f"roof (springline {geom.height:.3f} m <= cut {z_cuts[-2]:.3f} m)"
        )

    fuel = fuel_from_spec(spec, wood)
    t_room = ambient_from_spec(spec)
    electric = fuel is gas.ELECTRIC
    prod = gas.still_air(t_room) if electric else gas.products(fuel, air_ratio, t_room)
    if electric:
        wsgg = "transparent"
    grey, pwc, _ = _grey(prod, wsgg)
    ks = gasrad.grey_ks(grey, pwc)

    tier_order = list(range(levels)) if flow_direction == "up" else list(range(levels - 1, -1, -1))
    tier_to_gas = [0] * levels
    for gas_idx, t in enumerate(tier_order):
        tier_to_gas[t] = gas_idx

    lid_spec = _partial_lid_spec(spec, rf)
    cover_share = lid_spec[0] if lid_spec is not None else None
    if geom.plan == "rectangle":
        ray_zones, zone_meta = _box_stacked_zones(geom, z_cuts, cover_share)
    else:
        ray_zones, zone_meta = _cylinder_stacked_zones(geom, z_cuts, cover_share)

    settings, setting_boxes, settings_vol = _split_settings(spec, geom, load, z_cuts, tier_to_gas)

    regions = [
        rays.Region(
            tier_to_gas[t],
            (-BIG_REGION, -BIG_REGION, -BIG_REGION if t == 0 else z_cuts[t]),
            (BIG_REGION, BIG_REGION, BIG_REGION if t == levels - 1 else z_cuts[t + 1]),
        )
        for t in range(levels)
    ]
    gas_names = tuple(_tier_label(t, levels) for t in tier_order)

    vol = max(geom.volume - settings_vol, 1e-6)
    traced = rays.trace(
        [*ray_zones, *setting_boxes],
        (),
        rays=n_rays,
        seed=seed,
        volume=vol,
        regions=regions,
        gas=gas_names,
        ks=ks,
    )
    exchange = gasrad.exchange_zones(traced, grey, pwc)
    area_map = {n: float(a) for n, a in zip(traced.names, traced.areas, strict=True)}

    under_firebox = any(fb.lies == "under" or "under" in (fb.role or "") for fb in spec.fireboxes)
    faces: list[Face] = []
    openings: list[Opening] = []
    extra_steps: list[Step] = []
    soil: Ground | None = None

    for sname, base_face, t, z_lo, z_hi in zone_meta:
        got_soil = _build_tier_surface(
            spec,
            ch,
            rf,
            geom,
            sname,
            base_face,
            z_lo,
            z_hi,
            area_map,
            zone_idx=tier_to_gas[t],
            t_room=t_room,
            ground_soil=ground_soil,
            emissivity=emissivity,
            under_firebox=under_firebox,
            faces=faces,
            openings=openings,
            extra_steps=extra_steps,
        )
        if got_soil is not None:
            soil = got_soil

    if geom.plan == "rectangle":
        cross_area = geom.width * geom.length
        duct_d = _hydraulic(geom.width, geom.length)
    else:
        assert geom.diameter is not None
        cross_area = geom.floor_area
        duct_d = geom.diameter

    gases = tuple(
        Gas(
            _tier_label(t, levels),
            Flow(cross_area, z_cuts[t + 1] - z_cuts[t], duct_d, z_cuts[t + 1] - z_cuts[t]),
        )
        for t in tier_order
    )

    draft_path: dr.Path | None = None
    draft_table: dr.Table | None = None
    try:
        draft_path = draft_path_from_spec(spec)
        draft_table = dr.table(draft_path, prod, fuel=rated_fuel_from_spec(spec, fuel))
        extra_steps.extend(draft_table.steps)
    except HeatNotModelledError as exc:
        draft_path = None
        extra_steps.append(Step(name="Draft path omitted", value=str(exc)))

    path_zones: list[tuple[str, int]] = [(g.name, i) for i, g in enumerate(gases)]
    path_zones.append(("chamber", levels - 1))
    path_zones.append(("firebox", 0))

    elements = elements_from_spec(spec, ch.name, faces=faces, areas=area_map) if electric else None
    steps = (
        *prod.steps,
        *traced.steps,
        *extra_steps,
        Step(name="Convection inside", value=CONVECTION, note=CONVECTION_NOTE),
    )
    return ZoneModel(
        products=prod,
        exchange=exchange,
        names=traced.names,
        faces=tuple(faces),
        settings=tuple(settings),
        openings=tuple(openings),
        gas=gases,
        t_room=t_room,
        draft=draft_table,
        steps=steps,
        ground=soil,
        path=draft_path,
        path_zones=tuple(path_zones),
        elements=elements,
    )
