"""Circular domed multi-firebox coal downdraft kiln (Design 3).

Models Mansimran Singh's coal-fired circular domed natural-downdraft kiln in New Delhi
(Olsen, *The Kiln Book*, 4th ed., pp. 133-135 & p. 207, Figs. 5-9 to 5-17):
- 84 in ID × 60 in springing height circular brick chamber under a 24 in brick dome pierced
  by cooling & vapor holes, braced by perimeter steel strap bands, with an arched loading door.
- Four radial coal fireboxes on 45°/135°/225°/315° diagonals, each with arched stoking mouth,
  36 in deep ash-pit opening, grate bars, and 9 in recessed notched wall bagwall/inlets.
- 12 floor exit flues (6 × 6 in) above a collection chamber connected by an underground 24 × 16 in
  brick flue tunnel (~25-30 ft) to a freestanding 24 × 24 in × 30 ft brick stack with damper.

Coordinate frame: chamber center at ``(0, 0)``, arched door at ``-y`` (180°), connecting flue
and chimney along ``+y`` (0°), ``z = 0`` at chamber floor top. Lengths are metres.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import build123d as bd
from pydantic import Field

from kilndesigner.resolved import laid
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.solid import KilnPart, Solid, box, common, cylinder_at, less, profile
from kilndesigner.resolved.steel import IN as STEEL_IN
from kilndesigner.resolved.steel import FlatBar, HoopBand

RING_SEGMENTS = 16


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class CoalFire(Strict):
    moisture: Value
    heating_value: Value
    air_ratio: Value
    reducing_ratio: Value
    reduce_from: Value
    climb: Value


class DowndraftRoundChamber(Strict):
    diameter: Value
    height: Value
    wall: Value
    floor_thickness: Value
    material: Value
    floor_material: Value


class DowndraftDome(Strict):
    rise: Value
    thickness: Value
    vent_count: Value
    vent_diameter: Value
    material: Value


class RadialFirebox(Strict):
    count: Value
    width: Value
    depth: Value
    above_grate: Value
    below_grate: Value
    wall: Value
    stoke_width: Value
    stoke_height: Value
    inlet_width: Value
    inlet_height: Value
    bagwall_height: Value
    bar_count: Value
    bar_size: Value
    material: Value
    grate_material: Value


class RoundDoor(Strict):
    width: Value
    height: Value
    material: Value


class DowndraftFloorExits(Strict):
    width: Value
    length: Value
    collection_height: Value
    channel_width: Value
    channel_height: Value
    channel_length: Value
    wall: Value
    material: Value


class DetachedChimney(Strict):
    width: Value
    depth: Value
    height: Value
    wall: Value
    damper_thickness: Value
    material: Value
    damper_material: Value


class RoundSetting(Strict):
    shelf_diameter: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value


class RoundBands(Strict):
    count: Value
    width: Value
    thickness: Value


class DowndraftShell(Strict):
    brick_emissivity: Value


class DowndraftPrinted(Strict):
    chamber_diameter: Value | None = None
    chamber_height: Value | None = None
    dome_rise: Value | None = None
    chimney_height: Value | None = None
    chimney_width: Value | None = None


class RoundDowndraftKiln(Resolved):
    """Circular domed multi-firebox coal-fired natural downdraft kiln."""

    kind: Literal["round-downdraft"]
    brick: BrickModule
    chamber: DowndraftRoundChamber
    dome: DowndraftDome
    fireboxes: RadialFirebox
    door: RoundDoor
    exits: DowndraftFloorExits
    chimney: DetachedChimney
    setting: RoundSetting
    bands: RoundBands
    fire: CoalFire
    shell: DowndraftShell
    load: Load
    site: Site
    rating: Rating
    printed: DowndraftPrinted = Field(default_factory=DowndraftPrinted)


@dataclass(frozen=True)
class RoundDowndraftGeometry:
    brick_length: float
    brick_width: float
    brick_thickness: float
    diameter: float
    height: float
    wall: float
    floor_thickness: float
    dome_rise: float
    dome_thickness: float
    vent_count: int
    vent_diameter: float
    fb_count: int
    fb_width: float
    fb_depth: float
    above_grate: float
    below_grate: float
    fb_wall: float
    stoke_width: float
    stoke_height: float
    inlet_width: float
    inlet_height: float
    bagwall_height: float
    bar_count: int
    bar_size: float
    door_width: float
    door_height: float
    exit_width: float
    exit_length: float
    collection_height: float
    channel_width: float
    channel_height: float
    channel_length: float
    flue_wall: float
    chimney_width: float
    chimney_depth: float
    chimney_height: float
    chimney_wall: float
    damper_thickness: float
    shelf_diameter: float
    shelf_thickness: float
    tiers: int
    post_size: float
    band_count: int
    band_width: float
    band_thickness: float

    @classmethod
    def of(cls, kiln: RoundDowndraftKiln) -> RoundDowndraftGeometry:
        b, c, dm, fb = kiln.brick, kiln.chamber, kiln.dome, kiln.fireboxes
        dr, ex, ch, st, bn = kiln.door, kiln.exits, kiln.chimney, kiln.setting, kiln.bands
        g = cls(
            brick_length=b.length.metres(),
            brick_width=b.width.metres(),
            brick_thickness=b.thickness.metres(),
            diameter=c.diameter.metres(),
            height=c.height.metres(),
            wall=c.wall.metres(),
            floor_thickness=c.floor_thickness.metres(),
            dome_rise=dm.rise.metres(),
            dome_thickness=dm.thickness.metres(),
            vent_count=dm.vent_count.count(),
            vent_diameter=dm.vent_diameter.metres(),
            fb_count=fb.count.count(),
            fb_width=fb.width.metres(),
            fb_depth=fb.depth.metres(),
            above_grate=fb.above_grate.metres(),
            below_grate=fb.below_grate.metres(),
            fb_wall=fb.wall.metres(),
            stoke_width=fb.stoke_width.metres(),
            stoke_height=fb.stoke_height.metres(),
            inlet_width=fb.inlet_width.metres(),
            inlet_height=fb.inlet_height.metres(),
            bagwall_height=fb.bagwall_height.metres(),
            bar_count=fb.bar_count.count(),
            bar_size=fb.bar_size.metres(),
            door_width=dr.width.metres(),
            door_height=dr.height.metres(),
            exit_width=ex.width.metres(),
            exit_length=ex.length.metres(),
            collection_height=ex.collection_height.metres(),
            channel_width=ex.channel_width.metres(),
            channel_height=ex.channel_height.metres(),
            channel_length=ex.channel_length.metres(),
            flue_wall=ex.wall.metres(),
            chimney_width=ch.width.metres(),
            chimney_depth=ch.depth.metres(),
            chimney_height=ch.height.metres(),
            chimney_wall=ch.wall.metres(),
            damper_thickness=ch.damper_thickness.metres(),
            shelf_diameter=st.shelf_diameter.metres(),
            shelf_thickness=st.shelf_thickness.metres(),
            tiers=st.tiers.count(),
            post_size=st.post_size.metres(),
            band_count=bn.count.count(),
            band_width=bn.width.metres(),
            band_thickness=bn.thickness.metres(),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        if min(self.brick_length, self.brick_width, self.brick_thickness) <= 0:
            raise ValueError("brick module dimensions must be positive")
        if min(self.diameter, self.height, self.wall, self.floor_thickness) <= 0:
            raise ValueError("chamber diameter, height, wall, and floor thickness must be positive")
        if min(self.dome_rise, self.dome_thickness, self.vent_diameter) <= 0 or self.vent_count < 1:
            raise ValueError("dome rise, thickness, and cooling/vapor vents must be positive")
        if (
            self.fb_count < 2
            or min(self.fb_width, self.fb_depth, self.above_grate, self.below_grate, self.fb_wall)
            <= 0
        ):
            raise ValueError("firebox count and dimensions must be positive")
        if (
            min(
                self.stoke_width,
                self.stoke_height,
                self.inlet_width,
                self.inlet_height,
                self.bagwall_height,
            )
            <= 0
        ):
            raise ValueError("firebox stoke, inlet, and bagwall dimensions must be positive")
        if self.bar_count < 1 or self.bar_size <= 0:
            raise ValueError("firebox grate bars must be positive")
        if (
            not 0 < self.door_width < self.diameter * 0.7
            or not 0 < self.door_height <= self.height + self.dome_rise * 0.35
        ):
            raise ValueError("arched loading door must fit cylinder front wall")
        if (
            min(
                self.exit_width,
                self.exit_length,
                self.collection_height,
                self.channel_width,
                self.channel_height,
                self.channel_length,
                self.flue_wall,
            )
            <= 0
        ):
            raise ValueError("floor exit and flue channel dimensions must be positive")
        if (
            min(
                self.chimney_width,
                self.chimney_depth,
                self.chimney_height,
                self.chimney_wall,
                self.damper_thickness,
            )
            <= 0
        ):
            raise ValueError("chimney and damper dimensions must be positive")
        if (
            self.tiers < 1
            or min(self.shelf_diameter, self.shelf_thickness, self.post_size) <= 0
            or self.shelf_diameter > self.diameter + laid.HAIR
        ):
            raise ValueError("setting furniture must be positive and fit inside chamber")
        if self.band_count < 1 or min(self.band_width, self.band_thickness) <= 0:
            raise ValueError("exterior steel bands must have positive dimensions")

    @property
    def r_in(self) -> float:
        return self.diameter / 2

    @property
    def r_out(self) -> float:
        return self.r_in + self.wall

    @property
    def sub_floor_z(self) -> float:
        return -self.floor_thickness - self.collection_height

    @property
    def foundation_z(self) -> float:
        return self.sub_floor_z - self.floor_thickness

    @property
    def pit_floor_z(self) -> float:
        return self.sub_floor_z

    @property
    def dome_radius(self) -> float:
        return (self.r_in**2 + self.dome_rise**2) / (2.0 * self.dome_rise)

    def dome_in_z(self, r: float) -> float:
        rd = self.dome_radius
        zc = self.height + self.dome_rise - rd
        return zc + math.sqrt(max(0.0, rd * rd - min(r, self.r_in) ** 2))

    @property
    def top_z(self) -> float:
        return max(
            self.height + self.dome_rise + self.dome_thickness,
            self.pit_floor_z + self.chimney_height,
        )

    @property
    def chimney_y0(self) -> float:
        return self.r_out + self.channel_length

    @property
    def chimney_y1(self) -> float:
        return self.chimney_y0 + self.chimney_depth

    @property
    def chimney_back_y(self) -> float:
        return self.chimney_y1 + self.chimney_wall

    @property
    def exit_count(self) -> int:
        return 12

    @property
    def exit_area(self) -> float:
        return self.exit_count * self.exit_width * self.exit_length

    @property
    def inlet_area(self) -> float:
        return self.fb_count * self.inlet_width * self.inlet_height

    @property
    def chimney_area(self) -> float:
        return self.chimney_width * self.chimney_depth

    @property
    def chamber_volume(self) -> float:
        dome_vol = math.pi * self.dome_rise / 6.0 * (3.0 * self.r_in**2 + self.dome_rise**2)
        return math.pi * self.r_in**2 * self.height + dome_vol

    @property
    def firebox_bearings(self) -> tuple[float, ...]:
        if self.fb_count == 4:
            return (45.0, 135.0, 225.0, 315.0)
        return tuple(360.0 * (i + 0.5) / self.fb_count for i in range(self.fb_count))

    @property
    def exit_centers(self) -> tuple[tuple[float, float], ...]:
        pitch_y = 0.3048
        x_col = min(self.r_in * 0.32, 0.24)
        x_out = min(self.r_in * 0.68, x_col + 0.25 + self.exit_width)
        pts: list[tuple[float, float]] = []
        for sgn in (-1.0, 1.0):
            for idx in (-1.5, -0.5, 0.5, 1.5):
                pts.append((sgn * x_col, idx * pitch_y))
            for idx in (-0.5, 0.5):
                pts.append((sgn * x_out, idx * pitch_y))
        return tuple(pts)


RoundDowndraftSolid = Solid[RoundDowndraftGeometry]


def _floor_flues_and_chimney(kiln: RoundDowndraftKiln, g: RoundDowndraftGeometry) -> list[KilnPart]:
    """Sub-floor collection pit, 12-hole chamber floor, 25 ft tunnel & detached 30 ft stack."""
    parts: list[KilnPart] = []
    fl_mat = kiln.chamber.floor_material.text()
    ex_mat = kiln.exits.material.text()
    ch_mat = kiln.chimney.material.text()
    dm_mat = kiln.chimney.damper_material.text()

    # Foundation pad under chamber & collection box (z: foundation_z .. sub_floor_z)
    parts.append(
        KilnPart(
            "chamber pit base",
            "floor",
            fl_mat,
            cylinder_at((0.0, 0.0, g.foundation_z), (0.0, 0.0, 1.0), g.r_out, g.floor_thickness),
        )
    )
    # Collection box ring walls inside sub-floor under chamber (r_coll .. r_in)
    r_coll = min(g.r_in * 0.78, 0.85)
    chan_cut = box(
        (-g.channel_width / 2, r_coll - 0.15, g.sub_floor_z),
        (
            g.channel_width / 2,
            g.r_out + 0.10,
            g.sub_floor_z + min(g.collection_height, g.channel_height),
        ),
    )
    parts.extend(
        laid.ring_course_parts(
            "collection wall",
            "floor",
            fl_mat,
            r_coll,
            g.r_in,
            g.sub_floor_z,
            -g.floor_thickness,
            RING_SEGMENTS,
            cutters=(chan_cut,),
        )
    )
    # Chamber floor slab pierced by 12 6x6 in exit flues (z: -floor_thickness .. 0)
    exit_cuts = [
        box(
            (xc - g.exit_width / 2, yc - g.exit_length / 2, -g.floor_thickness - 0.05),
            (xc + g.exit_width / 2, yc + g.exit_length / 2, 0.05),
        )
        for xc, yc in g.exit_centers
    ]
    parts.extend(
        laid.ring_course_parts(
            "chamber floor",
            "floor",
            fl_mat,
            0.0,
            g.r_in,
            -g.floor_thickness,
            0.0,
            RING_SEGMENTS,
            cutters=exit_cuts,
        )
    )

    # Horizontal underground brick connecting flue (y: r_out .. chimney_y0), trimmed at r_out
    ch_w2 = g.channel_width / 2
    ch_out = ch_w2 + g.flue_wall
    outer_cyl = cylinder_at(
        (0.0, 0.0, g.foundation_z - 0.2), (0.0, 0.0, 1.0), g.r_out, g.top_z + 1.0
    )
    y_chan0 = max(g.r_in + 0.05, math.sqrt(max(0.0, g.r_out**2 - ch_out**2)))
    y_chan1 = g.chimney_y0
    z_ch_top = g.sub_floor_z + g.channel_height
    z_ch_roof = z_ch_top + g.flue_wall

    # Channel bottom + walls + cover slab (kind="chimney-base" connects cleanly to chimney)
    parts.append(
        KilnPart(
            "flue channel floor",
            "chimney-base",
            ex_mat,
            less(
                box((-ch_out, y_chan0, g.foundation_z), (ch_out, y_chan1, g.sub_floor_z)), outer_cyl
            ),
        )
    )
    for tag, sx0, sx1 in (("left", -ch_out, -ch_w2), ("right", ch_w2, ch_out)):
        parts.append(
            KilnPart(
                f"flue channel {tag}",
                "chimney-base",
                ex_mat,
                less(box((sx0, y_chan0, g.sub_floor_z), (sx1, y_chan1, z_ch_top)), outer_cyl),
            )
        )
    parts.append(
        KilnPart(
            "flue channel roof",
            "chimney-base",
            ex_mat,
            less(box((-ch_out, y_chan0, z_ch_top), (ch_out, y_chan1, z_ch_roof)), outer_cyl),
        )
    )

    # Detached 24 x 24 in x 30 ft brick stack at y in [chimney_y0 .. chimney_back_y]
    cw2 = g.chimney_width / 2
    cw_out = cw2 + g.chimney_wall
    parts.append(
        KilnPart(
            "chimney base",
            "chimney-base",
            ch_mat,
            box((-cw_out, g.chimney_y0, g.foundation_z), (cw_out, g.chimney_back_y, g.sub_floor_z)),
        )
    )
    bore = box(
        (-cw2, g.chimney_y0, g.sub_floor_z - 0.02),
        (cw2, g.chimney_y1, g.sub_floor_z + g.chimney_height + 0.05),
    )
    flue_in = box(
        (-ch_w2, g.chimney_y0 - 0.05, g.sub_floor_z), (ch_w2, g.chimney_y0 + 0.05, z_ch_top)
    )
    damper_slot = box(
        (-cw2 - 0.02, g.chimney_y0 - 0.02, z_ch_top + 0.15),
        (cw2 + 0.02, g.chimney_back_y + 0.02, z_ch_top + 0.15 + g.damper_thickness),
    )
    parts.extend(
        laid.coursed_wall_parts(
            "chimney",
            "chimney",
            ch_mat,
            (-cw_out, g.chimney_y0, g.sub_floor_z),
            (cw_out, g.chimney_back_y, g.sub_floor_z + g.chimney_height),
            "x",
            brick_length=g.brick_length * 1.5,
            course_height=g.brick_thickness * 3.0,
            cutters=(bore, flue_in, damper_slot),
            stagger=1,
        )
    )
    parts.append(
        KilnPart(
            "chimney damper",
            "damper",
            dm_mat,
            box(
                (-cw2, g.chimney_y0 + 0.1 * g.chimney_depth, z_ch_top + 0.15),
                (cw2, g.chimney_back_y + 0.20, z_ch_top + 0.15 + g.damper_thickness),
            ),
        )
    )
    return parts


def _chamber_fireboxes_and_dome(
    kiln: RoundDowndraftKiln, g: RoundDowndraftGeometry
) -> list[KilnPart]:
    """Chamber wall, 4 radial coal fireboxes, arched door, brick dome & vents, steel bands."""
    parts: list[KilnPart] = []
    w_mat = kiln.chamber.material.text()
    fb_mat = kiln.fireboxes.material.text()
    gr_mat = kiln.fireboxes.grate_material.text()
    dr_mat = kiln.door.material.text()
    dm_mat = kiln.dome.material.text()

    outer_cyl = cylinder_at(
        (0.0, 0.0, g.foundation_z - 0.2), (0.0, 0.0, 1.0), g.r_out, g.top_z + 1.0
    )

    # Door cut & bricked door at bearing 180° (-y)
    dw2 = g.door_width / 2
    r_arch = min(dw2, 0.35 * g.door_height)
    spr = g.door_height - r_arch
    d_pts = [(-dw2, 0.0), (-dw2, spr)]
    for k in range(1, 10):
        ang = math.pi - math.pi * k / 10
        d_pts.append((r_arch * math.cos(ang), spr + r_arch * math.sin(ang)))
    d_pts.extend([(dw2, spr), (dw2, 0.0)])
    door_cut = profile(d_pts, -g.r_out - 0.08, -g.r_in + 0.08)

    wall_ring_shell = cylinder_at(
        (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), g.r_out, g.height
    ) - cylinder_at((0.0, 0.0, -0.05), (0.0, 0.0, 1.0), g.r_in, g.height + 0.10)
    assert isinstance(wall_ring_shell, bd.Part)
    door_mask = common(profile(d_pts, -g.r_out - 0.02, -g.r_in + 0.02), wall_ring_shell)
    for ci, bp in enumerate(
        laid.coursed_wall_parts(
            "door",
            "door",
            dr_mat,
            (-dw2, -g.r_out, 0.0),
            (dw2, -g.r_in, g.door_height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            mask=door_mask,
            stagger=1,
        )
    ):
        parts.append(KilnPart(f"door {ci + 1}", "door", dr_mat, bp.solid))

    # Firebox wall inlet/notch cuts + exterior radial fireboxes + interior bagwalls
    wall_cuts: list[bd.Part] = [door_cut]
    fl_mat = kiln.chamber.floor_material.text()
    grate_z = g.pit_floor_z + g.below_grate
    fb_top = grate_z + g.above_grate
    fb_w2 = g.fb_width / 2
    fb_hw = fb_w2 + g.fb_wall
    fb_r0 = g.r_in
    fb_r1 = g.r_out + g.fb_depth
    fb_r_out = fb_r1 + g.fb_wall

    for fb_idx, deg in enumerate(g.firebox_bearings, start=1):
        rot = bd.Rot(0, 0, deg)
        # Inlet arch/slot cut radially through outer chamber wall (+y local -> rotated)
        inlet_y0 = fb_r0 - 0.05
        inlet_y1 = g.r_out + 0.08
        inlet_cut = rot * box(
            (-g.inlet_width / 2, inlet_y0, max(0.0, grate_z)),
            (g.inlet_width / 2, inlet_y1, max(0.0, grate_z) + g.inlet_height),
        )
        wall_cuts.append(inlet_cut)

        # Exterior firebox housing conformed against r_out cylinder (0 overlaps!)
        pit_open = box((-fb_w2, g.r_out - 0.05, g.pit_floor_z), (fb_w2, fb_r_out + 0.05, grate_z))
        stoke_open = box(
            (-g.stoke_width / 2, fb_r1 - 0.05, grate_z),
            (g.stoke_width / 2, fb_r_out + 0.05, grate_z + g.stoke_height),
        )
        fb_y_start = g.r_in + 0.02
        parts.append(
            KilnPart(
                f"fb{fb_idx} base",
                "floor",
                fl_mat,
                less(
                    rot
                    * box((-fb_hw, fb_y_start, g.foundation_z), (fb_hw, fb_r_out, g.pit_floor_z)),
                    outer_cyl,
                ),
            )
        )
        for tag, sx0, sx1 in (("left", -fb_hw, -fb_w2), ("right", fb_w2, fb_hw)):
            side_b = less(
                rot * box((sx0, fb_y_start, g.pit_floor_z), (sx1, fb_r_out, fb_top)), outer_cyl
            )
            parts.append(KilnPart(f"fb{fb_idx} {tag} wall", "firebox", fb_mat, side_b))
        open_cut = rot * (pit_open + stoke_open)
        assert isinstance(open_cut, bd.Part)
        front_b = less(
            rot * box((-fb_w2, fb_r1, g.pit_floor_z), (fb_w2, fb_r_out, fb_top)),
            open_cut,
        )
        parts.append(KilnPart(f"fb{fb_idx} front", "firebox", fb_mat, front_b))
        parts.append(
            KilnPart(
                f"fb{fb_idx} plug",
                "plug",
                dr_mat,
                rot
                * box(
                    (-g.stoke_width / 2, fb_r1, grate_z),
                    (g.stoke_width / 2, fb_r_out, grate_z + g.stoke_height),
                ),
            )
        )
        parts.append(
            KilnPart(
                f"fb{fb_idx} roof",
                "firebox",
                fb_mat,
                less(
                    rot * box((-fb_hw, fb_y_start, fb_top), (fb_hw, fb_r_out, fb_top + g.fb_wall)),
                    outer_cyl,
                ),
            )
        )
        # Grate bars inside firebox outside chamber wall
        bar_y0 = g.r_out + 0.02
        for bi in range(g.bar_count):
            yc = bar_y0 + (bi + 0.5) * max(0.05, fb_r1 - bar_y0) / g.bar_count
            parts.append(
                KilnPart(
                    f"fb{fb_idx} grate {bi + 1}",
                    "grate",
                    gr_mat,
                    rot
                    * box(
                        (-fb_w2, yc - g.bar_size / 2, grate_z - g.bar_size),
                        (fb_w2, yc + g.bar_size / 2, grate_z),
                    ),
                )
            )
        # Interior curved bagwall curbing in front of firebox inlet (inside r_in)
        bw_thick = 0.114
        bw_r_in = g.r_in - g.inlet_height * 0.45 - bw_thick
        parts.append(
            KilnPart(
                f"fb{fb_idx} bagwall",
                "bag-wall",
                fb_mat,
                rot
                * box(
                    (-g.inlet_width * 0.65, bw_r_in, 0.0),
                    (g.inlet_width * 0.65, bw_r_in + bw_thick, g.bagwall_height),
                ),
            )
        )

    # Outer wall connecting channel cut at 0° (+y)
    chan_cut = box(
        (-g.channel_width / 2, g.r_in - 0.05, g.sub_floor_z),
        (g.channel_width / 2, g.r_out + 0.05, min(0.0, g.sub_floor_z + g.channel_height)),
    )
    wall_cuts.append(chan_cut)

    # Outer brick wall sub-floor (-floor_thickness..0) + main chamber cylinder (0..height)
    parts.extend(
        laid.ring_course_parts(
            "chamber subwall",
            "wall",
            w_mat,
            g.r_in,
            g.r_out,
            g.sub_floor_z,
            0.0,
            RING_SEGMENTS,
            cutters=(chan_cut,),
        )
    )
    n_courses = max(6, min(10, round(g.height / (2.5 * g.brick_thickness))))
    for ci in range(n_courses):
        za = g.height * ci / n_courses
        zb = g.height * (ci + 1) / n_courses
        parts.extend(
            laid.ring_course_parts(
                f"chamber wall c{ci + 1}",
                "wall",
                w_mat,
                g.r_in,
                g.r_out,
                za,
                zb,
                RING_SEGMENTS,
                angle_offset=11.25 if ci % 2 == 1 else 0.0,
                cutters=wall_cuts,
            )
        )

    # Dome cooling & vapor vents pierced vertically through dome crown & shoulder
    vent_cuts: list[bd.Part] = [
        cylinder_at(
            (0.0, 0.0, g.height - 0.05),
            (0.0, 0.0, 1.0),
            g.vent_diameter / 2,
            g.dome_rise + g.dome_thickness + 0.2,
        )
    ]
    if g.vent_count > 1:
        r_v = 0.52 * g.r_in
        for vi in range(g.vent_count - 1):
            ang = 2.0 * math.pi * vi / max(1, g.vent_count - 1)
            vent_cuts.append(
                cylinder_at(
                    (r_v * math.cos(ang), r_v * math.sin(ang), g.height - 0.05),
                    (0.0, 0.0, 1.0),
                    g.vent_diameter / 2,
                    g.dome_rise + g.dome_thickness + 0.2,
                )
            )

    rd = g.dome_radius
    zc = g.height + g.dome_rise - rd
    a_max = math.asin(min(0.99, g.r_in / rd))
    n_dome = 5
    for di in range(n_dome):
        a0 = a_max * (n_dome - di) / n_dome
        a1 = a_max * (n_dome - di - 1) / n_dome
        r0_in, z0_in = rd * math.sin(a0), zc + rd * math.cos(a0)
        r1_in, z1_in = rd * math.sin(a1), zc + rd * math.cos(a1)
        r0_out = g.r_out if di == 0 else (rd + g.dome_thickness) * math.sin(a0)
        z0_out = zc + (rd + g.dome_thickness) * math.cos(a0)
        r1_out = 0.0 if di == n_dome - 1 else (rd + g.dome_thickness) * math.sin(a1)
        z1_out = zc + (rd + g.dome_thickness) * math.cos(a1)
        parts.extend(
            laid.dome_course_parts(
                f"dome r{di + 1}",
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
                RING_SEGMENTS,
                angle_offset=11.25 if di % 2 == 1 else 0.0,
                cutters=vent_cuts,
            )
        )

    # Exterior steel hoop bands near chamber wall top & springline
    door_arc = math.degrees(2.0 * math.asin(min(0.99, (g.door_width / 2.0) / g.r_in)))
    band_sec = FlatBar(
        name=f"{g.band_thickness / STEEL_IN:.3g}x{g.band_width / STEEL_IN:.3g}",
        thickness=g.band_thickness,
        width=g.band_width,
        weight=7850.0 * g.band_thickness * g.band_width,
        area=g.band_thickness * g.band_width,
    )
    for bi in range(g.band_count):
        bz = g.height - (bi + 0.5) * min(0.35, g.height * 0.22)
        hoop = HoopBand(
            name=f"steel band {bi + 1}",
            role="hoop band",
            section=band_sec,
            center=(0.0, 0.0, bz + g.band_width / 2),
            inner_radius=g.r_out,
            arc_deg=360.0 - door_arc - 2.0,
            start_deg=-90.0 + door_arc / 2.0 + 1.0,
            clamping_lugs=True,
        ).solid
        parts.append(KilnPart(f"steel band {bi + 1}", "steel", "carbon steel", hoop))

    # Saggar/shelf setting stacks inside chamber
    sr = g.shelf_diameter / 2
    tier_h = max(0.10, (g.height - g.tiers * g.shelf_thickness - 0.08) / g.tiers)
    ps = g.post_size
    z = 0.0
    for tier in range(1, g.tiers + 1):
        r_p = sr * 0.72
        for pi in range(4):
            ang = math.pi * (0.25 + 0.5 * pi)
            px, py = r_p * math.cos(ang), r_p * math.sin(ang)
            parts.append(
                KilnPart(
                    f"setting post t{tier} #{pi + 1}",
                    "post",
                    w_mat,
                    box((px - ps / 2, py - ps / 2, z), (px + ps / 2, py + ps / 2, z + tier_h)),
                )
            )
        parts.append(
            KilnPart(
                f"setting shelf {tier}",
                "shelf",
                fl_mat,
                cylinder_at((0.0, 0.0, z + tier_h), (0.0, 0.0, 1.0), sr, g.shelf_thickness),
            )
        )
        z += tier_h + g.shelf_thickness

    return parts


def build(kiln: RoundDowndraftKiln) -> RoundDowndraftSolid:
    """Build the brick-by-brick OpenCascade solid of a circular coal downdraft kiln."""
    g = RoundDowndraftGeometry.of(kiln)
    parts: list[KilnPart] = [
        *_floor_flues_and_chimney(kiln, g),
        *_chamber_fireboxes_and_dome(kiln, g),
    ]
    return Solid(g, tuple(parts))
