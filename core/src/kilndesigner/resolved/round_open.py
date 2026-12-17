"""Circular open-top updraft & muffle kilns fired with wood (Design 3).

Supports four historical circular updraft architectures in *The Kiln Book* (4th ed.):
- **``umbrella``** (*Moveros*, Spain, pp. 153-154, Figs. 6-3..6-5): 5 ft ID granite/clay
  cylinder over an under-floor round firebox with triangular stone mouth, central cylindrical
  trunk pedestal supporting a 13-spoke radial umbrella floor, and firing shard cap.
- **``dome-holes``** (*Niñodaguia*, Spain, pp. 156-157, Figs. 6-14..6-18): 7 ft ID brick cylinder
  over a sunken round firebox with round-headed mouth, perforated domed brick floor pierced by
  circular inlet holes around a 12 in keystone, and firing shard cap.
- **``trench-pit``** (*Singh low-fire*, New Delhi, pp. 155-156, Figs. 6-9..6-13): 5 ft ID brick
  cylinder over a domed brick floor pierced by 6 radial rectangular + 1 central round inlet above
  a sunken ember pit fed via an exterior sloping firing trench, topped with a porous shard cap.
- **``muffle``** (*Kenzan enamel*, Japan, p. 165, Fig. 6-47): 2.5 ft ID circular outer kiln heated
  by an external front wood firebox over iron grate bars, housing an inner circular clay muffle
  on a tapered pedestal with 3-tier radial wedges, two 7-hole side bands, and flanged muffle lid.

Coordinate frame: kiln cylinder axis on ``(0, 0)``, ``-y`` toward firebox mouth/front, ``z = 0``
at chamber floor springing rim (or muffle base level). Lengths are metres.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import build123d as bd
from pydantic import Field

from kilndesigner.resolved import laid
from kilndesigner.resolved.groundhog import WoodFire
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.solid import (
    MM,
    KilnPart,
    Solid,
    along_profile,
    box,
    cylinder_at,
    profile,
)

OPEN_SEGMENTS = 16


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class OpenChamber(Strict):
    diameter: Value
    height: Value
    wall: Value
    floor_mode: Value  # "umbrella" | "dome-holes" | "trench-pit" | "muffle"
    material: Value


class OpenFloor(Strict):
    thickness: Value
    rise: Value
    inlet_count: Value
    inlet_width: Value
    inlet_length: Value
    inlet_radius: Value
    center_hole_diameter: Value | None = None
    spoke_count: Value | None = None
    trunk_diameter: Value | None = None
    material: Value


class OpenFirebox(Strict):
    height: Value
    diameter: Value
    wall: Value
    mouth_shape: Value  # "triangle" | "round-head" | "rectangle"
    mouth_width: Value
    mouth_height: Value
    mouth_rise: Value | None = None
    trench_length: Value | None = None
    trench_width: Value | None = None
    trench_depth: Value | None = None
    grate_height: Value | None = None
    bar_count: Value | None = None
    bar_thickness: Value | None = None
    material: Value
    grate_material: Value | None = None


class OpenCap(Strict):
    cover_thickness: Value
    exhaust_diameter: Value
    cover_material: Value
    muffle_diameter: Value | None = None
    muffle_height: Value | None = None
    muffle_wall: Value | None = None
    muffle_pedestal_height: Value | None = None
    muffle_hole_width: Value | None = None
    muffle_hole_height: Value | None = None
    muffle_band_count: Value | None = None
    muffle_holes_per_band: Value | None = None
    muffle_material: Value | None = None


class OpenSetting(Strict):
    shelf_diameter: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value


class OpenShell(Strict):
    brick_emissivity: Value


class OpenPrinted(Strict):
    chamber_diameter: Value | None = None
    chamber_height: Value | None = None
    firebox_height: Value | None = None
    mouth_width: Value | None = None
    mouth_height: Value | None = None


class RoundOpenKiln(Resolved):
    """Circular open-top updraft or exterior-muffle wood-fired kiln."""

    kind: Literal["round-open"]
    brick: BrickModule
    chamber: OpenChamber
    floor: OpenFloor
    firebox: OpenFirebox
    cap: OpenCap
    setting: OpenSetting
    fire: WoodFire
    shell: OpenShell
    load: Load
    site: Site
    rating: Rating
    printed: OpenPrinted = Field(default_factory=OpenPrinted)


@dataclass(frozen=True)
class RoundOpenGeometry:
    brick_length: float
    brick_width: float
    brick_thickness: float
    floor_mode: Literal["umbrella", "dome-holes", "trench-pit", "muffle"]
    diameter: float
    height: float
    wall: float
    floor_thickness: float
    floor_rise: float
    inlet_count: int
    inlet_width: float
    inlet_length: float
    inlet_radius: float
    center_hole_diameter: float
    spoke_count: int
    trunk_diameter: float
    fb_height: float
    fb_diameter: float
    fb_wall: float
    mouth_shape: Literal["triangle", "round-head", "rectangle"]
    mouth_width: float
    mouth_height: float
    mouth_rise: float
    trench_length: float
    trench_width: float
    trench_depth: float
    grate_height: float
    bar_count: int
    bar_thickness: float
    cover_thickness: float
    exhaust_diameter: float
    muffle_diameter: float
    muffle_height: float
    muffle_wall: float
    muffle_pedestal_height: float
    muffle_hole_width: float
    muffle_hole_height: float
    muffle_band_count: int
    muffle_holes_per_band: int
    shelf_diameter: float
    shelf_thickness: float
    tiers: int
    post_size: float

    @classmethod
    def of(cls, kiln: RoundOpenKiln) -> RoundOpenGeometry:
        b, c, fl, fb = kiln.brick, kiln.chamber, kiln.floor, kiln.firebox
        cp, st = kiln.cap, kiln.setting
        fm = c.floor_mode.text()
        if fm not in ("umbrella", "dome-holes", "trench-pit", "muffle"):
            raise ValueError(
                "chamber.floor_mode must be 'umbrella', 'dome-holes', 'trench-pit', or "
                f"'muffle'; got {fm!r}"
            )
        floor_mode: Literal["umbrella", "dome-holes", "trench-pit", "muffle"] = (
            "umbrella"
            if fm == "umbrella"
            else (
                "dome-holes"
                if fm == "dome-holes"
                else ("trench-pit" if fm == "trench-pit" else "muffle")
            )
        )
        ms = fb.mouth_shape.text()
        if ms not in ("triangle", "round-head", "rectangle"):
            raise ValueError(
                f"firebox.mouth_shape must be 'triangle', 'round-head', or 'rectangle'; got {ms!r}"
            )
        mouth_shape: Literal["triangle", "round-head", "rectangle"] = (
            "triangle"
            if ms == "triangle"
            else ("round-head" if ms == "round-head" else "rectangle")
        )

        g = cls(
            brick_length=b.length.metres(),
            brick_width=b.width.metres(),
            brick_thickness=b.thickness.metres(),
            floor_mode=floor_mode,
            diameter=c.diameter.metres(),
            height=c.height.metres(),
            wall=c.wall.metres(),
            floor_thickness=fl.thickness.metres(),
            floor_rise=fl.rise.metres(),
            inlet_count=fl.inlet_count.count(),
            inlet_width=fl.inlet_width.metres(),
            inlet_length=fl.inlet_length.metres(),
            inlet_radius=fl.inlet_radius.metres(),
            center_hole_diameter=(
                fl.center_hole_diameter.metres() if fl.center_hole_diameter is not None else 0.0
            ),
            spoke_count=fl.spoke_count.count() if fl.spoke_count is not None else 0,
            trunk_diameter=fl.trunk_diameter.metres() if fl.trunk_diameter is not None else 0.0,
            fb_height=fb.height.metres(),
            fb_diameter=fb.diameter.metres(),
            fb_wall=fb.wall.metres(),
            mouth_shape=mouth_shape,
            mouth_width=fb.mouth_width.metres(),
            mouth_height=fb.mouth_height.metres(),
            mouth_rise=fb.mouth_rise.metres() if fb.mouth_rise is not None else 0.0,
            trench_length=fb.trench_length.metres() if fb.trench_length is not None else 0.0,
            trench_width=fb.trench_width.metres() if fb.trench_width is not None else 0.0,
            trench_depth=fb.trench_depth.metres() if fb.trench_depth is not None else 0.0,
            grate_height=fb.grate_height.metres() if fb.grate_height is not None else 0.0,
            bar_count=fb.bar_count.count() if fb.bar_count is not None else 0,
            bar_thickness=fb.bar_thickness.metres() if fb.bar_thickness is not None else 0.03,
            cover_thickness=cp.cover_thickness.metres(),
            exhaust_diameter=cp.exhaust_diameter.metres(),
            muffle_diameter=cp.muffle_diameter.metres() if cp.muffle_diameter is not None else 0.0,
            muffle_height=cp.muffle_height.metres() if cp.muffle_height is not None else 0.0,
            muffle_wall=cp.muffle_wall.metres() if cp.muffle_wall is not None else 0.0,
            muffle_pedestal_height=(
                cp.muffle_pedestal_height.metres() if cp.muffle_pedestal_height is not None else 0.0
            ),
            muffle_hole_width=(
                cp.muffle_hole_width.metres() if cp.muffle_hole_width is not None else 0.0
            ),
            muffle_hole_height=(
                cp.muffle_hole_height.metres() if cp.muffle_hole_height is not None else 0.0
            ),
            muffle_band_count=(
                cp.muffle_band_count.count() if cp.muffle_band_count is not None else 0
            ),
            muffle_holes_per_band=(
                cp.muffle_holes_per_band.count() if cp.muffle_holes_per_band is not None else 0
            ),
            shelf_diameter=st.shelf_diameter.metres(),
            shelf_thickness=st.shelf_thickness.metres(),
            tiers=st.tiers.count(),
            post_size=st.post_size.metres(),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        if min(self.brick_length, self.brick_width, self.brick_thickness) <= 0:
            raise ValueError("brick module dimensions must be positive")
        if min(self.diameter, self.height, self.wall, self.floor_thickness) <= 0:
            raise ValueError("chamber diameter, height, wall, and floor thickness must be positive")
        if (
            min(
                self.fb_height,
                self.fb_diameter,
                self.fb_wall,
                self.mouth_width,
                self.mouth_height,
            )
            <= 0
        ):
            raise ValueError("firebox and mouth dimensions must be positive")
        if self.inlet_count < 1 or min(self.inlet_width, self.inlet_length) <= 0:
            raise ValueError("floor/flame inlet count and dimensions must be positive")
        if min(self.cover_thickness, self.exhaust_diameter) <= 0:
            raise ValueError("cap/lid cover thickness and exhaust diameter must be positive")
        if self.exhaust_diameter >= self.diameter - 0.05:
            raise ValueError("exhaust opening must be smaller than chamber diameter")
        if self.floor_mode == "umbrella" and (self.spoke_count < 3 or self.trunk_diameter <= 0):
            raise ValueError("umbrella floor requires at least 3 spokes and positive trunk")
        if (
            self.floor_mode == "trench-pit"
            and min(self.trench_length, self.trench_width, self.trench_depth) <= 0
        ):
            raise ValueError("trench-pit mode requires positive trench dimensions")
        if self.floor_mode == "muffle":
            if (
                min(
                    self.muffle_diameter,
                    self.muffle_height,
                    self.muffle_wall,
                    self.muffle_pedestal_height,
                )
                <= 0
            ):
                raise ValueError("muffle mode requires positive muffle and pedestal dimensions")
            if self.muffle_diameter + 2 * self.muffle_wall >= self.diameter - 0.04:
                raise ValueError("muffle outer diameter must leave flame annulus inside chamber")
            if self.grate_height <= 0 or self.bar_count < 1:
                raise ValueError("muffle mode requires grated firebox")
        if self.tiers < 1 or min(self.shelf_diameter, self.shelf_thickness, self.post_size) <= 0:
            raise ValueError("setting shelf and post sizes must be positive")
        set_span = self.muffle_diameter if self.floor_mode == "muffle" else self.diameter
        if self.shelf_diameter > set_span + laid.HAIR:
            raise ValueError("setting shelves must fit inside active ware space")

    @property
    def r_in(self) -> float:
        return self.diameter / 2

    @property
    def r_out(self) -> float:
        return self.r_in + self.wall

    @property
    def fb_r_in(self) -> float:
        return self.fb_diameter / 2

    @property
    def fb_r_out(self) -> float:
        return self.fb_r_in + self.fb_wall

    @property
    def foundation_z(self) -> float:
        if self.floor_mode == "muffle":
            return -self.floor_thickness
        return -self.fb_height - self.floor_thickness

    @property
    def pit_floor_z(self) -> float:
        return 0.0 if self.floor_mode == "muffle" else -self.fb_height

    @property
    def floor_top_z(self) -> float:
        return 0.0

    @property
    def dome_curve(self) -> tuple[float, float]:
        r_c = (self.r_in**2 + self.floor_rise**2) / (2.0 * max(0.05, self.floor_rise))
        z_c = self.floor_rise - r_c
        return r_c, z_c

    @property
    def top_z(self) -> float:
        if self.floor_mode == "muffle":
            return max(
                self.height, self.muffle_pedestal_height + self.muffle_height + self.cover_thickness
            )
        return self.height + self.cover_thickness

    @property
    def front_y(self) -> float:
        if self.floor_mode == "trench-pit":
            return -self.r_out - self.trench_length - self.fb_wall
        if self.floor_mode == "muffle":
            return -self.r_out - self.fb_diameter - self.fb_wall
        return -max(self.r_out, self.fb_r_out)

    @property
    def chamber_volume(self) -> float:
        if self.floor_mode == "muffle":
            return math.pi * (self.muffle_diameter / 2) ** 2 * self.muffle_height
        return math.pi * self.r_in**2 * (self.height - 0.5 * self.floor_rise)

    @property
    def inlet_area(self) -> float:
        base = self.inlet_count * self.inlet_width * self.inlet_length
        extra = (
            math.pi * (self.center_hole_diameter / 2) ** 2 if self.center_hole_diameter > 0 else 0.0
        )
        return base + extra

    @property
    def exhaust_area(self) -> float:
        return math.pi * (self.exhaust_diameter / 2) ** 2


RoundOpenSolid = Solid[RoundOpenGeometry]


def _mouth_cutter(g: RoundOpenGeometry, y0: float, y1: float, z0: float) -> bd.Part:
    w2 = g.mouth_width / 2
    if g.mouth_shape == "triangle":
        pts = [(-w2, z0), (w2, z0), (0.0, z0 + g.mouth_height)]
        return profile(pts, y0, y1)
    if g.mouth_shape == "round-head":
        r = w2
        spr = z0 + max(0.05, g.mouth_height - max(r, g.mouth_rise))
        pts = [(-w2, z0), (-w2, spr)]
        rise = max(g.mouth_rise, 0.25 * g.mouth_width)
        for k in range(1, 10):
            ang = math.pi - math.pi * k / 10
            pts.append((w2 * math.cos(ang), spr + rise * math.sin(ang)))
        pts.extend([(w2, spr), (w2, z0)])
        return profile(pts, y0, y1)
    return box((-w2, y0, z0), (w2, y1, z0 + g.mouth_height))


def _floor_and_firebox_parts(kiln: RoundOpenKiln, g: RoundOpenGeometry) -> list[KilnPart]:
    """Under-floor firebox (or external muffle firebox/trench) + floor + support structure."""
    parts: list[KilnPart] = []
    fl_mat = kiln.floor.material.text()
    fb_mat = kiln.firebox.material.text()
    gr_mat = kiln.firebox.grate_material.text() if kiln.firebox.grate_material else fb_mat

    if g.floor_mode == "muffle":
        outer_cyl = cylinder_at(
            (0.0, 0.0, g.foundation_z - 0.1), (0.0, 0.0, 1.0), g.r_out, g.top_z + 1.0
        )
        # Solid circular hearth pad under kiln & front grate firebox
        parts.append(
            KilnPart(
                "chamber floor",
                "floor",
                fl_mat,
                cylinder_at((0.0, 0.0, g.foundation_z), (0.0, 0.0, 1.0), g.r_in, g.floor_thickness),
            )
        )
        # External front wood firebox joined cleanly against circular cylinder at r_out
        fb_w2 = g.mouth_width / 2
        fb_hw = fb_w2 + g.fb_wall
        fb_y1 = -g.r_in + 0.02
        fb_y0 = -g.r_out - g.fb_diameter
        fb_f = fb_y0 - g.fb_wall
        floor_p = box((-fb_hw, fb_f, g.foundation_z), (fb_hw, fb_y1, 0.0)) - outer_cyl
        assert isinstance(floor_p, bd.Part)
        parts.append(KilnPart("firebox floor", "floor", fl_mat, floor_p))
        fb_cuts = [
            box((-fb_w2, -g.r_out - 0.05, 0.0), (fb_w2, -g.r_in + 0.05, g.mouth_height)),
        ]
        for tag, sx0, sx1 in (("left", -fb_hw, -fb_w2), ("right", fb_w2, fb_hw)):
            for p in laid.coursed_wall_parts(
                f"firebox {tag} wall",
                "firebox",
                fb_mat,
                (sx0, fb_f, 0.0),
                (sx1, fb_y1, g.fb_height),
                "y",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            ):
                trimmed = p.solid - outer_cyl
                if isinstance(trimmed, bd.Part) and float(trimmed.volume) > 1.0:
                    parts.append(KilnPart(p.name, p.kind, p.material, trimmed))
        roof_p = (
            box((-fb_hw, fb_f, g.fb_height), (fb_hw, fb_y1, g.fb_height + g.fb_wall)) - outer_cyl
        )
        assert isinstance(roof_p, bd.Part)
        parts.append(KilnPart("firebox roof", "firebox", fb_mat, roof_p))
        # Transverse grate bearers resting between side walls + longitudinal grate bars on top
        bz0 = g.grate_height - 2.0 * g.bar_thickness
        bz1 = g.grate_height - g.bar_thickness
        parts.append(
            KilnPart(
                "grate bearer front",
                "grate",
                gr_mat,
                box((-fb_w2, fb_y0, bz0), (fb_w2, fb_y0 + 0.03, bz1)),
            )
        )
        parts.append(
            KilnPart(
                "grate bearer back",
                "grate",
                gr_mat,
                box((-fb_w2, -g.r_out - 0.03, bz0), (fb_w2, -g.r_out, bz1)),
            )
        )
        bar_w = g.mouth_width / (2 * g.bar_count + 1)
        for bi in range(g.bar_count):
            xc = -fb_w2 + (2 * bi + 1.5) * bar_w
            parts.append(
                KilnPart(
                    f"grate bar {bi + 1}",
                    "grate",
                    gr_mat,
                    box(
                        (xc - bar_w * 0.45, fb_y0, g.grate_height - g.bar_thickness),
                        (xc + bar_w * 0.45, -g.r_out, g.grate_height),
                    ),
                )
            )
        # Outer circular wall with firebox throat cut
        z_courses = max(4, min(14, round(g.height / g.brick_thickness)))
        for ci in range(z_courses):
            za = g.height * ci / z_courses
            zb = g.height * (ci + 1) / z_courses
            parts.extend(
                laid.ring_course_parts(
                    f"wall c{ci + 1}",
                    "wall",
                    kiln.chamber.material.text(),
                    g.r_in,
                    g.r_out,
                    za,
                    zb,
                    OPEN_SEGMENTS,
                    angle_offset=11.25 if ci % 2 == 1 else 0.0,
                    cutters=fb_cuts if za < g.mouth_height else (),
                )
            )
        return parts

    # Under-floor firebox floor disk (r_out radius at pit_floor_z - floor_thickness .. pit_floor_z)
    parts.append(
        KilnPart(
            "firebox base",
            "floor",
            fb_mat,
            cylinder_at(
                (0.0, 0.0, g.foundation_z),
                (0.0, 0.0, 1.0),
                max(g.r_out, g.fb_r_out),
                g.floor_thickness,
            ),
        )
    )

    mouth = _mouth_cutter(
        g, -max(g.r_out, g.fb_r_out) - 0.15, -min(g.r_in, g.fb_r_in) + 0.15, g.pit_floor_z
    )
    fb_wall_cuts = [mouth]
    fb_z0 = g.pit_floor_z
    fb_z1 = -g.floor_thickness

    if g.floor_mode == "trench-pit":
        outer_cyl = cylinder_at(
            (0.0, 0.0, g.foundation_z - 0.1),
            (0.0, 0.0, 1.0),
            max(g.r_out, g.fb_r_out),
            g.top_z + 1.0,
        )
        tw2 = g.trench_width / 2
        tw_out = tw2 + g.fb_wall
        ty1 = -g.fb_r_in + 0.02
        ty0 = -g.r_out - g.trench_length
        tf = ty0 - g.fb_wall
        trench_fl = (
            along_profile(
                [
                    (ty0, fb_z0),
                    (ty1, fb_z0),
                    (ty1, fb_z0 + 0.08),
                    (ty0, fb_z0 + g.trench_depth * 0.55),
                ],
                -tw2,
                tw2,
            )
            - outer_cyl
        )
        assert isinstance(trench_fl, bd.Part)
        parts.append(KilnPart("trench floor", "chimney-base", fb_mat, trench_fl))
        for tag, sx0, sx1 in (("left", -tw_out, -tw2), ("right", tw2, tw_out)):
            for p in laid.coursed_wall_parts(
                f"trench {tag} wall",
                "chimney-base",
                fb_mat,
                (sx0, tf, fb_z0),
                (sx1, ty1, fb_z0 + g.trench_depth),
                "y",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            ):
                trimmed = p.solid - outer_cyl
                if isinstance(trimmed, bd.Part) and float(trimmed.volume) > 1.0:
                    parts.append(KilnPart(p.name, p.kind, p.material, trimmed))
        parts.extend(
            laid.coursed_wall_parts(
                "trench front curb",
                "chimney-base",
                fb_mat,
                (-tw2, tf, fb_z0),
                (tw2, ty0, fb_z0 + g.trench_depth),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
        fb_wall_cuts.append(
            box((-tw2, -g.fb_r_out - 0.10, fb_z0), (tw2, -g.fb_r_in + 0.10, fb_z0 + g.mouth_height))
        )

    fb_courses = max(3, min(8, round((fb_z1 - fb_z0) / (2.0 * g.brick_thickness))))
    for ci in range(fb_courses):
        za = fb_z0 + (fb_z1 - fb_z0) * ci / fb_courses
        zb = fb_z0 + (fb_z1 - fb_z0) * (ci + 1) / fb_courses
        parts.extend(
            laid.ring_course_parts(
                f"firebox wall c{ci + 1}",
                "firebox",
                fb_mat,
                g.fb_r_in,
                max(g.r_out, g.fb_r_out),
                za,
                zb,
                OPEN_SEGMENTS,
                angle_offset=11.25 if ci % 2 == 1 else 0.0,
                cutters=fb_wall_cuts if za < fb_z0 + g.mouth_height else (),
            )
        )

    if g.floor_mode == "umbrella":
        # Central trunk column + radial 13-spoke umbrella floor
        r_tr = g.trunk_diameter / 2
        parts.append(
            KilnPart(
                "umbrella trunk",
                "pier",
                fl_mat,
                cylinder_at(
                    (0.0, 0.0, fb_z0), (0.0, 0.0, 1.0), r_tr, g.fb_height - g.floor_thickness
                ),
            )
        )
        parts.append(
            KilnPart(
                "umbrella hub",
                "floor",
                fl_mat,
                cylinder_at(
                    (0.0, 0.0, -g.floor_thickness),
                    (0.0, 0.0, 1.0),
                    max(r_tr * 1.4, 0.25),
                    g.floor_thickness,
                ),
            )
        )
        # Outer radial ring shoulder securing spokes inside chamber cylinder wall
        rim_parts = laid.ring_course_parts(
            "floor rim ledge",
            "floor",
            fl_mat,
            g.r_in,
            max(g.r_out, g.fb_r_out),
            -g.floor_thickness,
            0.0,
            OPEN_SEGMENTS,
        )
        parts.extend(rim_parts)
        r_hub = max(r_tr * 1.4, 0.25)
        for si_idx in range(g.spoke_count):
            ang = 2.0 * math.pi * si_idx / g.spoke_count
            w_spoke = 0.5 * g.inlet_width
            pts = [
                (r_hub, -w_spoke * 0.75),
                (g.r_in + 0.015, -w_spoke),
                (g.r_in + 0.015, w_spoke),
                (r_hub, w_spoke * 0.75),
            ]
            rot_pts = [
                (x * math.cos(ang) - y * math.sin(ang), x * math.sin(ang) + y * math.cos(ang))
                for x, y in pts
            ]
            spoke = bd.Pos(0, 0, -g.floor_thickness * MM) * bd.extrude(
                bd.make_face(bd.Polyline(*[(x * MM, y * MM) for x, y in rot_pts], close=True)),
                amount=g.floor_thickness * MM,
            )
            assert isinstance(spoke, bd.Part)
            sbb = spoke.bounding_box()
            for rp in rim_parts:
                rbb = rp.solid.bounding_box()
                if not (
                    rbb.max.X < sbb.min.X
                    or rbb.min.X > sbb.max.X
                    or rbb.max.Y < sbb.min.Y
                    or rbb.min.Y > sbb.max.Y
                ):
                    spoke = spoke - rp.solid
                    assert isinstance(spoke, bd.Part)
            parts.append(KilnPart(f"umbrella spoke {si_idx + 1}", "floor", fl_mat, spoke))
    else:
        # Domed perforated brick floor (Niñodaguia or Singh low-fire)
        floor_holes: list[bd.Part] = []
        if g.center_hole_diameter > 0:
            floor_holes.append(
                cylinder_at(
                    (0.0, 0.0, -g.floor_thickness - 0.1),
                    (0.0, 0.0, 1.0),
                    g.center_hole_diameter / 2,
                    g.floor_thickness + g.floor_rise + 0.25,
                )
            )
        n_rings = max(4, min(6, round(g.inlet_count / 3))) if g.inlet_count > 10 else 1
        if n_rings == 1:
            for hi in range(g.inlet_count):
                ang = 2.0 * math.pi * hi / g.inlet_count
                xc = g.inlet_radius * math.cos(ang)
                yc = g.inlet_radius * math.sin(ang)
                floor_holes.append(
                    box(
                        (xc - g.inlet_width / 2, yc - g.inlet_length / 2, -g.floor_thickness - 0.1),
                        (xc + g.inlet_width / 2, yc + g.inlet_length / 2, g.floor_rise + 0.2),
                    )
                )
        else:
            per_ring = max(4, g.inlet_count // 2)
            for r_frac, cnt in ((0.48, per_ring), (0.76, g.inlet_count - per_ring)):
                rr = g.r_in * r_frac
                for hi in range(cnt):
                    ang = 2.0 * math.pi * hi / cnt + (0.2 if r_frac > 0.6 else 0.0)
                    floor_holes.append(
                        cylinder_at(
                            (rr * math.cos(ang), rr * math.sin(ang), -g.floor_thickness - 0.1),
                            (0.0, 0.0, 1.0),
                            0.5 * g.inlet_width,
                            g.floor_thickness + g.floor_rise + 0.25,
                        )
                    )
        n_dome = 4
        r_c_out, zc_dome = g.dome_curve
        r_c_in = max(0.05, r_c_out - g.floor_thickness)
        a_max = math.asin(min(0.98, g.r_in / r_c_out))
        for di in range(n_dome):
            a0 = a_max * (n_dome - di) / n_dome
            a1 = a_max * (n_dome - di - 1) / n_dome
            r0_out = g.r_in if di == 0 else r_c_out * math.sin(a0)
            z0_out = zc_dome + r_c_out * math.cos(a0)
            r1_out = 0.0 if di == n_dome - 1 else r_c_out * math.sin(a1)
            z1_out = zc_dome + r_c_out * math.cos(a1)
            r0_in = min(r0_out - 0.01, r_c_in * math.sin(a0))
            z0_in = zc_dome + r_c_in * math.cos(a0)
            r1_in = 0.0 if di == n_dome - 1 else min(r1_out - 0.01, r_c_in * math.sin(a1))
            z1_in = zc_dome + r_c_in * math.cos(a1)
            parts.extend(
                laid.dome_course_parts(
                    f"floor dome r{di + 1}",
                    "floor",
                    fl_mat,
                    r0_in,
                    z0_in,
                    r1_in,
                    z1_in,
                    r0_out,
                    z0_out,
                    r1_out,
                    z1_out,
                    OPEN_SEGMENTS,
                    cutters=floor_holes,
                )
            )
        # Solid annular collar strictly outside r_in connecting dome springing to wall
        parts.extend(
            laid.ring_course_parts(
                "floor dome skewback",
                "floor",
                fl_mat,
                g.r_in,
                max(g.r_out, g.fb_r_out),
                -g.floor_thickness,
                0.0,
                OPEN_SEGMENTS,
            )
        )

    return parts


def _chamber_muffle_and_cap_parts(
    kiln: RoundOpenKiln, g: RoundOpenGeometry, prior_parts: list[KilnPart]
) -> list[KilnPart]:
    """Circular outer kiln walls, muffle (if present), top shard cap / lid, & setting."""
    parts: list[KilnPart] = []
    w_mat = kiln.chamber.material.text()
    c_mat = kiln.cap.cover_material.text()
    ex_r = g.exhaust_diameter / 2

    if g.floor_mode == "muffle":
        m_mat = kiln.cap.muffle_material.text() if kiln.cap.muffle_material else w_mat
        m_r_in = g.muffle_diameter / 2
        m_r_out = m_r_in + g.muffle_wall
        z_m0 = g.muffle_pedestal_height
        z_m1 = z_m0 + g.muffle_height
        # Tapered pedestal sitting on chamber floor
        parts.extend(
            laid.taper_ring_parts(
                "muffle pedestal",
                "pier",
                m_mat,
                0.0,
                m_r_out * 1.12,
                0.0,
                0.0,
                m_r_out * 0.92,
                z_m0,
                8,
            )
        )
        # Solid muffle floor disc
        parts.append(
            KilnPart(
                "muffle floor",
                "floor",
                m_mat,
                cylinder_at((0.0, 0.0, z_m0), (0.0, 0.0, 1.0), m_r_in, 0.025),
            )
        )
        # 2 bands of 7 side holes through muffle cylinder
        hole_cuts: list[bd.Part] = []
        for bi in range(g.muffle_band_count):
            zc = z_m0 + g.muffle_height * (0.28 + 0.36 * bi)
            for hi in range(g.muffle_holes_per_band):
                ang = 2.0 * math.pi * hi / g.muffle_holes_per_band
                hole_cuts.append(
                    bd.Pos(0, 0, zc * MM)
                    * bd.Rot(0, 0, math.degrees(ang))
                    * box(
                        (m_r_in - 0.04, -g.muffle_hole_width / 2, -g.muffle_hole_height / 2),
                        (m_r_out + 0.04, g.muffle_hole_width / 2, g.muffle_hole_height / 2),
                    )
                )
        muffle_walls = laid.ring_course_parts(
            "muffle wall",
            "wall-brick",
            m_mat,
            m_r_in,
            m_r_out,
            z_m0,
            z_m1,
            14,
            cutters=hole_cuts,
        )
        parts.extend(muffle_walls)
        # 3 radial wedge supports at 2 heights connecting muffle wall to outer wall (no overlaps)
        gap_in = m_r_out - 0.015
        gap_out = g.r_in + 0.015
        trim_solids = [p.solid for p in muffle_walls] + [
            p.solid for p in prior_parts if p.kind == "wall"
        ]
        for wl_i, z_frac in enumerate((0.35, 0.72), start=1):
            zw = z_m0 + g.muffle_height * z_frac
            for wi in range(3):
                ang = math.degrees(2.0 * math.pi * wi / 3.0 + 0.4)
                wedge: bd.Part = (
                    bd.Pos(0, 0, zw * MM)
                    * bd.Rot(0, 0, ang)
                    * box((gap_in, -0.025, -0.025), (gap_out, 0.025, 0.025))
                )
                wbb = wedge.bounding_box()
                for ts in trim_solids:
                    tbb = ts.bounding_box()
                    if not (
                        tbb.max.X < wbb.min.X
                        or tbb.min.X > wbb.max.X
                        or tbb.max.Y < wbb.min.Y
                        or tbb.min.Y > wbb.max.Y
                        or tbb.max.Z < wbb.min.Z
                        or tbb.min.Z > wbb.max.Z
                    ):
                        cut = wedge - ts
                        assert isinstance(cut, bd.Part)
                        wedge = cut
                parts.append(KilnPart(f"wedge tier {wl_i} #{wi + 1}", "pier", m_mat, wedge))
        # Flanged muffle lid with central circular exit flue
        lid_cut = cylinder_at(
            (0.0, 0.0, z_m1 - 0.05), (0.0, 0.0, 1.0), ex_r, g.cover_thickness + 0.1
        )
        parts.extend(
            laid.ring_course_parts(
                "muffle lid",
                "lid",
                c_mat,
                ex_r,
                m_r_out + 0.03,
                z_m1,
                z_m1 + g.cover_thickness,
                14,
                cutters=(lid_cut,),
            )
        )
        # Segmented annular rim damper tiles (muffle_out..r_in) leaving perimeter flue slots
        slot_cuts = [
            bd.Rot(0, 0, 22.5 + 45.0 * k)
            * box((m_r_out + 0.04, -0.04, z_m1 - 0.08), (g.r_in - 0.02, 0.04, z_m1 + 0.08))
            for k in range(8)
        ]
        parts.extend(
            laid.ring_course_parts(
                "annulus rim damper",
                "cap",
                c_mat,
                m_r_out + 0.03,
                g.r_in,
                z_m1 - 0.03,
                z_m1,
                16,
                cutters=slot_cuts,
            )
        )
    else:
        # Circular brick/stone outer wall from floor rim (0) to rim height (g.height)
        z_courses = max(4, min(14, round(g.height / (1.5 * g.brick_thickness))))
        for ci in range(z_courses):
            za = g.height * ci / z_courses
            zb = g.height * (ci + 1) / z_courses
            parts.extend(
                laid.ring_course_parts(
                    f"chamber wall c{ci + 1}",
                    "wall",
                    w_mat,
                    g.r_in,
                    g.r_out,
                    za,
                    zb,
                    OPEN_SEGMENTS,
                    angle_offset=11.25 if ci % 2 == 1 else 0.0,
                )
            )
        # Firing-state stacked shard cap with central exhaust aperture
        ex_cut = cylinder_at(
            (0.0, 0.0, g.height - 0.05), (0.0, 0.0, 1.0), ex_r, g.cover_thickness + 0.15
        )
        parts.extend(
            laid.ring_course_parts(
                "shard cover cap",
                "cap",
                c_mat,
                ex_r,
                g.r_out - 0.02,
                g.height,
                g.height + g.cover_thickness,
                OPEN_SEGMENTS,
                cutters=(ex_cut,),
            )
        )

    # Stacked setter/shelf furniture inside ware chamber or muffle
    sr = g.shelf_diameter / 2
    r_post = sr * 0.68
    if g.floor_mode in ("dome-holes", "trench-pit"):
        r_c_out, zc_dome = g.dome_curve
        z_start = zc_dome + math.sqrt(max(0.0, r_c_out**2 - r_post**2))
    elif g.floor_mode == "muffle":
        z_start = g.muffle_pedestal_height + 0.025
    else:
        z_start = 0.0
    dome_solids = (
        [p.solid for p in prior_parts if p.name.startswith("floor dome")]
        if g.floor_mode in ("dome-holes", "trench-pit")
        else []
    )
    avail_h = (g.muffle_height - 0.06) if g.floor_mode == "muffle" else (g.height - z_start - 0.06)
    tier_h = max(0.06, (avail_h - g.tiers * g.shelf_thickness) / g.tiers)
    ps = min(g.post_size, sr * 0.25)
    z = z_start
    for tier in range(1, g.tiers + 1):
        z0_p = z - 0.02 if (tier == 1 and dome_solids) else z
        for pi in range(3):
            ang = 2.0 * math.pi * pi / 3.0
            px, py = r_post * math.cos(ang), r_post * math.sin(ang)
            post: bd.Part = box(
                (px - ps / 2, py - ps / 2, z0_p), (px + ps / 2, py + ps / 2, z + tier_h)
            )
            if tier == 1 and dome_solids:
                pbb = post.bounding_box()
                for ds in dome_solids:
                    dbb = ds.bounding_box()
                    if not (
                        dbb.max.X < pbb.min.X
                        or dbb.min.X > pbb.max.X
                        or dbb.max.Y < pbb.min.Y
                        or dbb.min.Y > pbb.max.Y
                        or dbb.max.Z < pbb.min.Z
                        or dbb.min.Z > pbb.max.Z
                    ):
                        cut = post - ds
                        assert isinstance(cut, bd.Part)
                        post = cut
            parts.append(KilnPart(f"setting post t{tier} #{pi + 1}", "post", w_mat, post))
        parts.append(
            KilnPart(
                f"setting shelf {tier}",
                "shelf",
                kiln.floor.material.text(),
                cylinder_at((0.0, 0.0, z + tier_h), (0.0, 0.0, 1.0), sr, g.shelf_thickness),
            )
        )
        z += tier_h + g.shelf_thickness

    return parts


def build(kiln: RoundOpenKiln) -> RoundOpenSolid:
    """Build the brick-by-brick OpenCascade solid of a circular open-top or muffle kiln."""
    g = RoundOpenGeometry.of(kiln)
    fb_parts = _floor_and_firebox_parts(kiln, g)
    parts: list[KilnPart] = [
        *fb_parts,
        *_chamber_muffle_and_cap_parts(kiln, g, fb_parts),
    ]
    return Solid(g, tuple(parts))
