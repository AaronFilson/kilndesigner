"""Circular updraft bottle kiln (wood-stoked), laid segment by segment (Design 3).

Models the Breda bottle kiln at Segra Pottery, near Barcelona (Olsen, *The Kiln Book*,
4th ed., pp. 166-168, Figs. 6-49 to 6-53):
- 15 ft ID x 7 ft tall circular brick chamber (24 in wall) braced by 3 exterior steel
  hoop bands + vertical tie straps, with bricked loading door & spy plug above the stoking mouth.
- Sub-floor firebox with segmental mouth, sloped side ledges, 37 metal grate bars over a
  2 x 3.5 ft ash pit running 8 ft inward, feeding 24 perimeter floor inlets through the 14 in floor.
- 2 ft high perforated circular bagwall (openings 9 in apart) baffling direct flame inside inlets.
- 9 in brick dome ceiling perforated by 21 perimeter exit flues (4½ x 5 in at r = 73 in) with
  movable refractory damper blocks plus 8 inner dome exit flues.
- 25 ft tapered conical bottle chimney (152 in foot -> 144 in shoulder -> 60 in top, 9 in wall)
  with 21 radial cone holes (7 x 15 in) and cone cleaning door.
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
    revolve_profile,
)
from kilndesigner.resolved.steel import IN as STEEL_IN
from kilndesigner.resolved.steel import FlatBar, HoopBand

CONE_SEGMENTS = 21  # matches 21 perimeter exit flues & 21 chimney cone holes
STEEL_HOOP = "steel hoop"


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class RoundChamber(Strict):
    diameter: Value
    height: Value
    wall: Value
    material: Value


class RoundFloor(Strict):
    thickness: Value
    inlet_count: Value
    inlet_width: Value
    inlet_length: Value
    inlet_radius: Value
    material: Value


class RoundFirebox(Strict):
    mouth_width: Value
    mouth_height: Value
    ash_pit_width: Value
    below_grate: Value
    above_grate: Value
    length: Value
    bar_count: Value
    bar_gap: Value
    bar_thickness: Value
    material: Value
    grate_material: Value


class RoundBagwall(Strict):
    radius: Value
    height: Value
    thickness: Value
    hole_pitch: Value
    material: Value


class RoundDoor(Strict):
    width: Value
    height: Value
    spy_diameter: Value
    material: Value


class RoundDome(Strict):
    rise: Value
    thickness: Value
    perimeter_exits: Value
    perimeter_radius: Value
    center_exits: Value
    center_radius: Value
    exit_width: Value
    exit_length: Value
    damper_thickness: Value
    material: Value
    damper_material: Value


class RoundBottleChimney(Strict):
    foot_diameter: Value
    shoulder_height: Value
    shoulder_diameter: Value
    top_diameter: Value
    height: Value
    wall: Value
    cone_holes: Value
    cone_hole_width: Value
    cone_hole_height: Value
    cone_door_width: Value
    cone_door_height: Value
    material: Value


class RoundSetting(Strict):
    shelf_width: Value
    shelf_depth: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value


class RoundBands(Strict):
    count: Value
    width: Value
    thickness: Value


class RoundShell(Strict):
    brick_emissivity: Value


class RoundPrinted(Strict):
    chamber_diameter: Value | None = None
    chamber_height: Value | None = None
    chimney_height: Value | None = None
    perimeter_exits: Value | None = None
    cone_holes: Value | None = None


class RoundFuelKiln(Resolved):
    """Circular updraft bottle kiln (wood-fired)."""

    kind: Literal["round-fuel"]
    brick: BrickModule
    chamber: RoundChamber
    floor: RoundFloor
    firebox: RoundFirebox
    bagwall: RoundBagwall
    door: RoundDoor
    dome: RoundDome
    chimney: RoundBottleChimney
    setting: RoundSetting
    bands: RoundBands
    fire: WoodFire
    shell: RoundShell
    load: Load
    site: Site
    rating: Rating
    printed: RoundPrinted = Field(default_factory=RoundPrinted)


@dataclass(frozen=True)
class RoundFuelGeometry:
    brick_length: float
    brick_width: float
    brick_thickness: float
    diameter: float
    height: float
    wall: float
    floor_thickness: float
    inlet_count: int
    inlet_width: float
    inlet_length: float
    inlet_radius: float
    mouth_width: float
    mouth_height: float
    ash_pit_width: float
    below_grate: float
    above_grate: float
    fb_length: float
    bar_count: int
    bar_gap: float
    bar_thickness: float
    bag_radius: float
    bag_height: float
    bag_thickness: float
    bag_pitch: float
    door_width: float
    door_height: float
    spy_diameter: float
    dome_rise: float
    dome_thickness: float
    perim_exits: int
    perim_radius: float
    center_exits: int
    center_radius: float
    exit_width: float
    exit_length: float
    damper_thickness: float
    foot_diameter: float
    shoulder_height: float
    shoulder_diameter: float
    top_diameter: float
    chimney_height: float
    chimney_wall: float
    cone_holes: int
    cone_hole_width: float
    cone_hole_height: float
    cone_door_width: float
    cone_door_height: float
    shelf_width: float
    shelf_depth: float
    shelf_thickness: float
    tiers: int
    post_size: float
    band_count: int
    band_width: float
    band_thickness: float

    @classmethod
    def of(cls, kiln: RoundFuelKiln) -> RoundFuelGeometry:
        b = kiln.brick
        c, fl, fb, bg = kiln.chamber, kiln.floor, kiln.firebox, kiln.bagwall
        d, dm, ch, st, bd_s = kiln.door, kiln.dome, kiln.chimney, kiln.setting, kiln.bands
        g = cls(
            brick_length=b.length.metres(),
            brick_width=b.width.metres(),
            brick_thickness=b.thickness.metres(),
            diameter=c.diameter.metres(),
            height=c.height.metres(),
            wall=c.wall.metres(),
            floor_thickness=fl.thickness.metres(),
            inlet_count=fl.inlet_count.count(),
            inlet_width=fl.inlet_width.metres(),
            inlet_length=fl.inlet_length.metres(),
            inlet_radius=fl.inlet_radius.metres(),
            mouth_width=fb.mouth_width.metres(),
            mouth_height=fb.mouth_height.metres(),
            ash_pit_width=fb.ash_pit_width.metres(),
            below_grate=fb.below_grate.metres(),
            above_grate=fb.above_grate.metres(),
            fb_length=fb.length.metres(),
            bar_count=fb.bar_count.count(),
            bar_gap=fb.bar_gap.metres(),
            bar_thickness=fb.bar_thickness.metres(),
            bag_radius=bg.radius.metres(),
            bag_height=bg.height.metres(),
            bag_thickness=bg.thickness.metres(),
            bag_pitch=bg.hole_pitch.metres(),
            door_width=d.width.metres(),
            door_height=d.height.metres(),
            spy_diameter=d.spy_diameter.metres(),
            dome_rise=dm.rise.metres(),
            dome_thickness=dm.thickness.metres(),
            perim_exits=dm.perimeter_exits.count(),
            perim_radius=dm.perimeter_radius.metres(),
            center_exits=dm.center_exits.count(),
            center_radius=dm.center_radius.metres(),
            exit_width=dm.exit_width.metres(),
            exit_length=dm.exit_length.metres(),
            damper_thickness=dm.damper_thickness.metres(),
            foot_diameter=ch.foot_diameter.metres(),
            shoulder_height=ch.shoulder_height.metres(),
            shoulder_diameter=ch.shoulder_diameter.metres(),
            top_diameter=ch.top_diameter.metres(),
            chimney_height=ch.height.metres(),
            chimney_wall=ch.wall.metres(),
            cone_holes=ch.cone_holes.count(),
            cone_hole_width=ch.cone_hole_width.metres(),
            cone_hole_height=ch.cone_hole_height.metres(),
            cone_door_width=ch.cone_door_width.metres(),
            cone_door_height=ch.cone_door_height.metres(),
            shelf_width=st.shelf_width.metres(),
            shelf_depth=st.shelf_depth.metres(),
            shelf_thickness=st.shelf_thickness.metres(),
            tiers=st.tiers.count(),
            post_size=st.post_size.metres(),
            band_count=bd_s.count.count(),
            band_width=bd_s.width.metres(),
            band_thickness=bd_s.thickness.metres(),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        if min(self.brick_length, self.brick_width, self.brick_thickness) <= 0:
            raise ValueError("brick module sizes must be positive")
        if min(self.diameter, self.height, self.wall, self.floor_thickness) <= 0:
            raise ValueError("chamber diameter, height, wall, and floor thickness must be positive")
        if self.inlet_count < 4 or not 0 < self.inlet_radius < self.r_in - 0.1:
            raise ValueError("floor inlet ring must lie inside chamber wall")
        if (
            min(
                self.mouth_width,
                self.mouth_height,
                self.ash_pit_width,
                self.below_grate,
                self.above_grate,
                self.fb_length,
            )
            <= 0
        ):
            raise ValueError("firebox dimensions must be positive")
        if self.bar_count < 2 or self.bar_gap <= 0 or self.bar_pitch <= self.bar_gap:
            raise ValueError("grate bar count, gap, and pitch must be valid")
        if not 0 < self.bag_radius + self.bag_thickness < self.inlet_radius:
            raise ValueError("circular bagwall must stand inside perimeter inlet flues")
        if not 0 < self.door_width < self.diameter * 0.6 or not 0 < self.door_height <= self.height:
            raise ValueError("door must fit inside cylindrical chamber wall")
        if not 0 < self.spy_diameter < min(self.door_width, self.door_height) / 2:
            raise ValueError("door spy hole must fit inside doorway")
        if min(self.dome_rise, self.dome_thickness) <= 0:
            raise ValueError("dome rise and thickness must be positive")
        if not 0 < self.center_radius < self.perim_radius < self.foot_diameter / 2:
            raise ValueError("exit flue rings must fit inside bottle cone foot")
        if self.perim_exits < 4 or self.center_exits < 1:
            raise ValueError("dome exits must include perimeter and inner flues")
        if (
            min(self.chimney_height, self.chimney_wall, self.top_diameter, self.shoulder_diameter)
            <= 0
        ):
            raise ValueError("bottle chimney dimensions must be positive")
        if (
            self.shoulder_height >= self.chimney_height
            or self.top_diameter >= self.shoulder_diameter
        ):
            raise ValueError("bottle cone must taper upward to a narrower top than its shoulder")
        if self.cone_holes < 4 or min(self.cone_hole_width, self.cone_hole_height) <= 0:
            raise ValueError("cone holes must be positive")
        if (
            self.tiers < 1
            or min(self.shelf_width, self.shelf_depth, self.shelf_thickness, self.post_size) <= 0
        ):
            raise ValueError("setting dimensions and tier count must be positive")
        if self.shelf_width**2 + self.shelf_depth**2 > (2 * (self.bag_radius - 0.04)) ** 2:
            raise ValueError("setting shelves must fit inside circular bagwall")
        if self.band_count < 1 or min(self.band_width, self.band_thickness) <= 0:
            raise ValueError("steel bands must have positive count and dimensions")

    @property
    def r_in(self) -> float:
        return self.diameter / 2.0

    @property
    def r_out(self) -> float:
        return self.r_in + self.wall

    @property
    def foundation_z(self) -> float:
        return self.pit_floor_z - self.floor_thickness

    @property
    def pit_floor_z(self) -> float:
        return self.grate_top_z - self.below_grate

    @property
    def grate_top_z(self) -> float:
        return -self.floor_thickness - self.above_grate

    @property
    def firebox_top_z(self) -> float:
        return -self.floor_thickness

    @property
    def dome_radius(self) -> float:
        return (self.r_in**2 + self.dome_rise**2) / (2.0 * self.dome_rise)

    @property
    def dome_center_z(self) -> float:
        return self.height + self.dome_rise - self.dome_radius

    def dome_in_z(self, r: float) -> float:
        return self.dome_center_z + math.sqrt(max(0.0, self.dome_radius**2 - r**2))

    @property
    def dome_crown_z(self) -> float:
        return self.height + self.dome_rise

    @property
    def dome_top_z(self) -> float:
        return self.dome_crown_z + self.dome_thickness

    @property
    def bottle_foot_z(self) -> float:
        return self.dome_in_z(self.foot_diameter / 2.0)

    @property
    def bottle_top_z(self) -> float:
        return self.height + self.chimney_height

    @property
    def bar_pitch(self) -> float:
        return self.fb_length / self.bar_count

    @property
    def bar_width(self) -> float:
        return self.bar_pitch - self.bar_gap

    @property
    def chamber_volume(self) -> float:
        cap = math.pi * self.dome_rise * (3.0 * self.r_in**2 + self.dome_rise**2) / 6.0
        return math.pi * self.r_in**2 * self.height + cap

    @property
    def inlet_area(self) -> float:
        return self.inlet_count * self.inlet_width * self.inlet_length

    @property
    def exit_area(self) -> float:
        return (self.perim_exits + self.center_exits) * self.exit_width * self.exit_length

    @property
    def cone_top_area(self) -> float:
        return math.pi * (self.top_diameter / 2.0) ** 2


RoundFuelSolid = Solid[RoundFuelGeometry]


def _dome_pts(
    g: RoundFuelGeometry, steps: int = 8
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Sampled spherical dome intrados & extrados (r, z) points from perimeter r_in -> apex 0."""
    rd = g.dome_radius
    zc = g.dome_center_z
    th_edge = math.asin(min(g.r_in / rd, 1.0))
    inn: list[tuple[float, float]] = []
    out: list[tuple[float, float]] = []
    for i in range(steps + 1):
        th = th_edge * (1.0 - i / steps)
        ri = rd * math.sin(th)
        zi = zc + rd * math.cos(th)
        ro = (rd + g.dome_thickness) * math.sin(th)
        zo = zc + (rd + g.dome_thickness) * math.cos(th)
        if i == 0:
            inn.append((g.r_in, g.height))
            out.append((g.r_out, g.height))
        elif i == steps:
            inn.append((0.0, g.dome_crown_z))
            out.append((0.0, g.dome_top_z))
        else:
            inn.append((ri, zi))
            out.append((ro, zo))
    return inn, out


def _firebox_and_floor_parts(kiln: RoundFuelKiln, g: RoundFuelGeometry) -> list[KilnPart]:
    """Sub-floor plinth, tapered sloped-cheek firebox, 37 grate bars & 24-inlet perforated floor."""
    parts: list[KilnPart] = []
    fb_mat = kiln.firebox.material.text()
    fl_mat = kiln.floor.material.text()
    gr_mat = kiln.firebox.grate_material.text()

    # Sub-floor masonry below ash pit floor (continuous solid disk foundation)
    parts.extend(
        laid.ring_course_parts(
            "foundation",
            "floor",
            fl_mat,
            0.0,
            g.r_out,
            g.foundation_z,
            g.pit_floor_z,
            CONE_SEGMENTS,
        )
    )

    # Sub-floor firebox tunnel (-r_out .. grate end) + circular sub-floor distribution plenum
    y_grate_0 = -g.r_in
    y_grate_1 = y_grate_0 + g.fb_length
    mw2 = g.mouth_width / 2.0
    aw2 = g.ash_pit_width / 2.0
    mouth_tunnel = profile(
        [
            (-aw2, g.pit_floor_z - 0.02),
            (aw2, g.pit_floor_z - 0.02),
            (aw2, g.grate_top_z),
            (mw2, g.grate_top_z),
            (mw2, g.grate_top_z + g.mouth_height),
            (-mw2, g.grate_top_z + g.mouth_height),
            (-mw2, g.grate_top_z),
            (-aw2, g.grate_top_z),
        ],
        -g.r_out - 0.05,
        y_grate_1,
    )
    plenum = cylinder_at(
        (0.0, 0.0, g.grate_top_z),
        (0.0, 0.0, 1.0),
        g.inlet_radius + g.inlet_length,
        g.above_grate + 0.02,
    )
    bar_span_x = g.ash_pit_width + 0.14
    grate_pocket = box(
        (-bar_span_x / 2, y_grate_0, g.grate_top_z - g.bar_thickness),
        (bar_span_x / 2, y_grate_1, g.grate_top_z + 0.01),
    )

    z_splits = 4
    dz = (g.firebox_top_z - g.pit_floor_z) / z_splits
    for ci in range(z_splits):
        z0 = g.pit_floor_z + ci * dz
        z1 = z0 + dz
        parts.extend(
            laid.ring_course_parts(
                f"firebox plinth c{ci + 1}",
                "firebox",
                fb_mat,
                0.0,
                g.r_out,
                z0,
                z1,
                CONE_SEGMENTS,
                angle_offset=(ci % 2) * (180.0 / CONE_SEGMENTS),
                cutters=(mouth_tunnel, plenum, grate_pocket),
            )
        )

    # 37 metal grate bars spaced along the 8 ft firebox run, bearing cleanly on recessed pit ledges
    for bi in range(g.bar_count):
        yc = y_grate_0 + (bi + 0.5) * g.bar_pitch
        parts.append(
            KilnPart(
                f"grate bar {bi + 1}",
                "grate",
                gr_mat,
                box(
                    (-bar_span_x / 2, yc - g.bar_width / 2, g.grate_top_z - g.bar_thickness),
                    (bar_span_x / 2, yc + g.bar_width / 2, g.grate_top_z),
                ),
            )
        )

    # 14 in chamber floor slab perforated with 24 perimeter inlet flues
    inlet_cuts: list[bd.Part] = []
    for k in range(g.inlet_count):
        ang = 360.0 * k / g.inlet_count
        rad = math.radians(ang)
        cx, cy = g.inlet_radius * math.cos(rad), g.inlet_radius * math.sin(rad)
        inlet_cuts.append(
            bd.Pos(cx * MM, cy * MM, 0)
            * bd.Rot(0, 0, ang)
            * box(
                (-g.inlet_length / 2, -g.inlet_width / 2, g.firebox_top_z - 0.02),
                (g.inlet_length / 2, g.inlet_width / 2, 0.02),
            )
        )

    fl_mid = 0.5 * (g.firebox_top_z + 0.0)
    for fi, (fz0, fz1) in enumerate(((g.firebox_top_z, fl_mid), (fl_mid, 0.0)), start=1):
        parts.extend(
            laid.ring_course_parts(
                f"floor c{fi}",
                "floor",
                fl_mat,
                0.0,
                g.r_out,
                fz0,
                fz1,
                CONE_SEGMENTS,
                angle_offset=(fi % 2) * (180.0 / CONE_SEGMENTS),
                cutters=inlet_cuts,
            )
        )
    return parts


def _chamber_wall_bagwall_door_bands(kiln: RoundFuelKiln, g: RoundFuelGeometry) -> list[KilnPart]:
    """Perforated 2 ft bagwall, 24 in round wall, bricked door + spy plug & 3 steel bands."""
    parts: list[KilnPart] = []
    w_mat = kiln.chamber.material.text()
    bg_mat = kiln.bagwall.material.text()
    d_mat = kiln.door.material.text()

    # 2 ft perforated circular bagwall inside inlet ring (openings spaced 9 in apart)
    n_holes = max(8, round(2.0 * math.pi * g.bag_radius / g.bag_pitch))
    bag_cuts = [
        bd.Rot(0, 0, 360.0 * k / n_holes)
        * box(
            (g.bag_radius - 0.04, -0.05, 0.05),
            (g.bag_radius + g.bag_thickness + 0.04, 0.05, g.bag_height - 0.05),
        )
        for k in range(n_holes)
    ]
    parts.extend(
        laid.ring_course_parts(
            "bagwall",
            "bag-wall",
            bg_mat,
            g.bag_radius,
            g.bag_radius + g.bag_thickness,
            0.0,
            g.bag_height,
            CONE_SEGMENTS,
            cutters=bag_cuts,
        )
    )

    # Doorway opening on front (-y, -90 deg) directly above firebox mouth per Figs. 6-49 & 6-50
    door_cut = box(
        (-g.door_width / 2, -g.r_out - 0.05, 0.0), (g.door_width / 2, -g.r_in + 0.05, g.door_height)
    )
    n_lifts = 11
    dh = g.height / n_lifts
    for ci in range(n_lifts):
        z0 = ci * dh
        z1 = z0 + dh
        parts.extend(
            laid.ring_course_parts(
                f"wall c{ci + 1}",
                "wall",
                w_mat,
                g.r_in,
                g.r_out,
                z0,
                z1,
                CONE_SEGMENTS,
                angle_offset=(ci % 2) * (180.0 / CONE_SEGMENTS),
                cutters=(door_cut,),
            )
        )

    # Bricked curved door closure fitting doorway cutout + centered spy hole & plug
    spy_cut = cylinder_at(
        (0.0, -g.r_out - 0.02, 0.62 * g.door_height),
        (0.0, 1.0, 0.0),
        g.spy_diameter / 2,
        g.wall + 0.04,
    )
    door_arc = math.degrees(2.0 * math.asin(min(0.99, (g.door_width / 2.0) / g.r_in)))
    n_door_lifts = max(4, round(g.door_height / dh))
    ddh = g.door_height / n_door_lifts
    for di in range(n_door_lifts):
        dz0 = di * ddh
        dz1 = dz0 + ddh
        # Clip cylindrical door wedge by doorway flat jamb planes for clean zero-gap jamb fit
        wedge = revolve_profile(
            [(g.r_in, dz0), (g.r_out, dz0), (g.r_out, dz1), (g.r_in, dz1)],
            angle_deg=door_arc,
            start_deg=-90.0 - door_arc / 2.0,
        )
        wedge = wedge & door_cut - spy_cut
        assert isinstance(wedge, bd.Part)
        parts.append(KilnPart(f"door brick {di + 1}", "door", d_mat, wedge))

    parts.append(
        KilnPart(
            "door spy plug",
            "plug",
            d_mat,
            cylinder_at(
                (0.0, -g.r_out, 0.62 * g.door_height), (0.0, 1.0, 0.0), g.spy_diameter / 2, g.wall
            ),
        )
    )

    # External steel hoop bands around chamber wall + vertical stays segmented between hoops
    band_sec = FlatBar(
        name=f"{g.band_thickness / STEEL_IN:.3g}x{g.band_width / STEEL_IN:.3g}",
        thickness=g.band_thickness,
        width=g.band_width,
        weight=7850.0 * g.band_thickness * g.band_width,
        area=g.band_thickness * g.band_width,
    )
    band_zs = [g.height * (0.20 + 0.30 * idx) for idx in range(g.band_count)]
    for idx, bz in enumerate(band_zs, start=1):
        hoop = HoopBand(
            name=f"steel band {idx}",
            role="hoop band",
            section=band_sec,
            center=(0.0, 0.0, bz),
            inner_radius=g.r_out,
            arc_deg=360.0 - door_arc - 2.0,
            start_deg=-90.0 + door_arc / 2.0 + 1.0,
            clamping_lugs=True,
        ).solid
        parts.append(KilnPart(f"steel band {idx}", "steel", STEEL_HOOP, hoop))
    z_spans: list[tuple[float, float]] = []
    z_cur = 0.0
    for bz in sorted(band_zs):
        z_hi = bz - g.band_width / 2
        if z_hi > z_cur + 1e-4:
            z_spans.append((z_cur, z_hi))
        z_cur = bz + g.band_width / 2
    if g.height > z_cur + 1e-4:
        z_spans.append((z_cur, g.height))
    for si_idx, ang in enumerate((30.0, 150.0, 210.0, 330.0), start=1):
        for seg_i, (sz0, sz1) in enumerate(z_spans, start=1):
            stay = bd.Rot(0, 0, ang) * box(
                (g.r_out, -0.025, sz0),
                (g.r_out + g.band_thickness, 0.025, sz1),
            )
            parts.append(KilnPart(f"steel stay {si_idx}.{seg_i}", "steel", STEEL_HOOP, stay))
    return parts


def _dome_and_bottle_cone_parts(kiln: RoundFuelKiln, g: RoundFuelGeometry) -> list[KilnPart]:
    """9 in dome ceiling w/ 21 perimeter + 8 inner exits, damper blocks, & 25 ft bottle cone."""
    parts: list[KilnPart] = []
    dm_mat = kiln.dome.material.text()
    dp_mat = kiln.dome.damper_material.text()
    ch_mat = kiln.chimney.material.text()

    inn_pts, out_pts = _dome_pts(g, steps=6)

    # Exit flue cutters (21 perimeter at r = 73 in + 8 inner at r = 44 in offset 22.5 deg)
    exit_cuts: list[bd.Part] = []
    for k in range(g.perim_exits):
        ang = 360.0 * k / g.perim_exits
        rad = math.radians(ang)
        cx, cy = g.perim_radius * math.cos(rad), g.perim_radius * math.sin(rad)
        exit_cuts.append(
            bd.Pos(cx * MM, cy * MM, 0)
            * bd.Rot(0, 0, ang)
            * box(
                (-g.exit_length / 2, -g.exit_width / 2, g.height - 0.1),
                (g.exit_length / 2, g.exit_width / 2, g.dome_top_z + 0.1),
            )
        )
    for k in range(g.center_exits):
        ang = 22.5 + 360.0 * k / g.center_exits
        rad = math.radians(ang)
        cx, cy = g.center_radius * math.cos(rad), g.center_radius * math.sin(rad)
        exit_cuts.append(
            bd.Pos(cx * MM, cy * MM, 0)
            * bd.Rot(0, 0, ang)
            * box(
                (-g.exit_length / 2, -g.exit_width / 2, g.height - 0.1),
                (g.exit_length / 2, g.exit_width / 2, g.dome_top_z + 0.1),
            )
        )

    for ri in range(len(inn_pts) - 1):
        r0_in, z0_in = inn_pts[ri]
        r1_in, z1_in = inn_pts[ri + 1]
        r0_out, z0_out = out_pts[ri]
        r1_out, z1_out = out_pts[ri + 1]
        parts.extend(
            laid.dome_course_parts(
                f"dome r{ri + 1}",
                "arch",
                dm_mat,
                r0_in,
                z0_in,
                r1_in,
                z1_in,
                r0_out,
                z0_out,
                r1_out,
                z1_out,
                CONE_SEGMENTS,
                angle_offset=(ri % 2) * (180.0 / CONE_SEGMENTS),
                cutters=exit_cuts,
            )
        )

    # Single solid dome outer envelope to trim damper blocks & bottle cone seat cleanly
    dome_cutter = revolve_profile([(0.0, 0.0), (g.r_out, 0.0), *out_pts, (0.0, g.dome_top_z)])

    # 21 movable refractory damper blocks over perimeter exits, trimmed flush onto curved dome
    r_d = g.perim_radius - 0.04
    z_perim_top = g.dome_in_z(r_d - 0.05) + g.dome_thickness
    for k in range(g.perim_exits):
        ang = 360.0 * k / g.perim_exits
        rad = math.radians(ang)
        cx, cy = r_d * math.cos(rad), r_d * math.sin(rad)
        raw_block = (
            bd.Pos(cx * MM, cy * MM, 0)
            * bd.Rot(0, 0, ang)
            * box(
                (-0.045, -0.065, z_perim_top - 0.06),
                (0.045, 0.065, z_perim_top + g.damper_thickness),
            )
        )
        block = raw_block - dome_cutter
        assert isinstance(block, bd.Part)
        parts.append(KilnPart(f"damper block {k + 1}", "damper", dp_mat, block))

    # Tapered conical bottle chimney (foot -> shoulder -> top) seated flush on dome extrados
    z_foot = g.height + 0.10
    r_f_in, r_sh_in, r_t_in = g.foot_diameter / 2, g.shoulder_diameter / 2, g.top_diameter / 2
    z_dome_shoulder = g.dome_in_z(r_f_in) + g.dome_thickness
    hole_z0 = z_dome_shoulder + 0.02
    hole_z1 = hole_z0 + g.cone_hole_height
    z_sh = max(g.height + g.shoulder_height, hole_z1 + 0.08)
    z_top = g.bottle_top_z

    # 21 radial cone holes above dome shoulder + cone cleaning door
    hole_cuts: list[bd.Part] = []
    for k in range(g.cone_holes):
        ang = 360.0 * k / g.cone_holes
        rc = 0.5 * (r_f_in + r_f_in + g.chimney_wall)
        hx0 = rc - 0.35
        hole_cuts.append(
            bd.Rot(0, 0, ang)
            * box(
                (hx0, -g.cone_hole_width / 2, hole_z0),
                (rc + g.chimney_wall + 0.35, g.cone_hole_width / 2, hole_z1),
            )
        )
    cone_door_cut = box(
        (-g.cone_door_width / 2, r_sh_in - 0.25, z_sh + 0.15),
        (g.cone_door_width / 2, r_f_in + g.chimney_wall + 0.25, z_sh + 0.15 + g.cone_door_height),
    )

    parts.extend(
        laid.taper_ring_parts(
            "cone collar",
            "chimney",
            ch_mat,
            r_f_in,
            r_f_in + g.chimney_wall,
            z_foot,
            r_sh_in,
            r_sh_in + g.chimney_wall,
            z_sh,
            CONE_SEGMENTS,
            cutters=(dome_cutter, *hole_cuts, cone_door_cut),
        )
    )

    # Upper tapered bottle cone in 16 lifts, trimming lower lifts against dome/holes/door
    n_upper = 16
    for ui in range(n_upper):
        t0, t1 = ui / n_upper, (ui + 1) / n_upper
        uz0 = z_sh + t0 * (z_top - z_sh)
        uz1 = z_sh + t1 * (z_top - z_sh)
        ur0 = r_sh_in + t0 * (r_t_in - r_sh_in)
        ur1 = r_sh_in + t1 * (r_t_in - r_sh_in)
        lift_cuts: list[bd.Part] = []
        if uz0 < g.dome_top_z + 0.02:
            lift_cuts.append(dome_cutter)
        if uz0 < hole_z1 + 0.02:
            lift_cuts.extend(hole_cuts)
        if ui < 3:
            lift_cuts.append(cone_door_cut)
        parts.extend(
            laid.taper_ring_parts(
                f"cone r{ui + 1}",
                "chimney",
                ch_mat,
                ur0,
                ur0 + g.chimney_wall,
                uz0,
                ur1,
                ur1 + g.chimney_wall,
                uz1,
                CONE_SEGMENTS,
                angle_offset=((ui + 1) % 2) * (180.0 / CONE_SEGMENTS),
                cutters=lift_cuts,
            )
        )

    # Bricked cone cleaning door closure plug at cone_door_cut
    door_wall_cut = along_profile(
        [
            (r_sh_in + 0.05, z_sh + 0.15),
            (r_f_in + g.chimney_wall - 0.05, z_sh + 0.15),
            (r_sh_in + g.chimney_wall, z_sh + 0.15 + g.cone_door_height),
            (r_sh_in, z_sh + 0.15 + g.cone_door_height),
        ],
        -g.cone_door_width / 2,
        g.cone_door_width / 2,
    )
    parts.append(KilnPart("cone door closure", "plug", ch_mat, door_wall_cut))

    # Ware setting inside circular bagwall
    sx0, sy0 = -g.shelf_width / 2, -g.shelf_depth / 2
    ps = g.post_size
    tier_h = max(0.12, (g.height - g.tiers * g.shelf_thickness - 0.10) / g.tiers)
    z = 0.0
    for tier in range(1, g.tiers + 1):
        for px, py, tag in (
            (sx0, sy0, "fl"),
            (sx0 + g.shelf_width - ps, sy0, "fr"),
            (sx0, sy0 + g.shelf_depth - ps, "bl"),
            (sx0 + g.shelf_width - ps, sy0 + g.shelf_depth - ps, "br"),
        ):
            parts.append(
                KilnPart(
                    f"post t{tier} {tag}",
                    "post",
                    ch_mat,
                    box((px, py, z), (px + ps, py + ps, z + tier_h)),
                )
            )
        parts.append(
            KilnPart(
                f"shelf {tier}",
                "shelf",
                kiln.floor.material.text(),
                box(
                    (sx0, sy0, z + tier_h),
                    (sx0 + g.shelf_width, sy0 + g.shelf_depth, z + tier_h + g.shelf_thickness),
                ),
            )
        )
        z += tier_h + g.shelf_thickness
    return parts


def build(kiln: RoundFuelKiln) -> RoundFuelSolid:
    """Build the brick-by-brick OpenCascade solid of a circular updraft bottle kiln."""
    g = RoundFuelGeometry.of(kiln)
    parts: list[KilnPart] = [
        *_firebox_and_floor_parts(kiln, g),
        *_chamber_wall_bagwall_door_bands(kiln, g),
        *_dome_and_bottle_cone_parts(kiln, g),
    ]
    return Solid(g, tuple(parts))
