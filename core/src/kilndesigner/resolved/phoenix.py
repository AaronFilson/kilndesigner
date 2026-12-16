"""Phoenix-style under-floor Roman-arched firebox wood kiln, laid brick by brick (Design 3).

Covers George Wright's original 8-10 cu ft Portland kiln and the 40 cu ft New Hampshire
variation (Olsen, *The Kiln Book*, 4th ed., p. 147, Figs. 5-67 to 5-69):
- Single Roman-arched firebox running along the kiln beneath the chamber floor, stoked from the
  rear arched mouth directly underneath the chimney block, with crosswise grate bars over an
  ash pit.
- Front ``INLET FLUE`` rising through the floor behind the front wall into a cross-draft /
  downward-draft chamber covered by a longitudinal circular-segment brick vault (``spans: along``)
  springing from the front and back walls, with gable side walls clipped cleanly to the intrados.
- Bricked side or front loading doorway with seated refractory spy-hole plug, floor-level rear
  ``EXIT FLUE`` entering the shared-wall chimney above the firebox mouth, refractory top damper,
  setting shelves on brick posts, and bolted corner angle-iron bracing.

Coordinate frame:
- ``x`` across chamber width (``-width/2`` left to ``+width/2`` right)
- ``y`` along draft from inside front wall (``0``) to inside back wall (``depth``); chimney behind
- ``z`` vertical from chamber floor top (``0``); firebox drops to ``-(floor + above + below)``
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
    Curve,
    KilnPart,
    Solid,
    along_profile,
    box,
    common,
    cylinder_at,
    profile,
)
from kilndesigner.resolved.steel import Member, angle

ARCH_VOUS_TARGET_M = 2.5 * laid.IN
ANGLE_IRON = "angle iron"


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class PhoenixChamber(Strict):
    width: Value
    depth: Value
    height: Value  # floor top to longitudinal arch springing line
    wall: Value
    material: Value


class PhoenixArch(Strict):
    rise: Value
    thickness: Value
    material: Value


class PhoenixFloor(Strict):
    thickness: Value
    material: Value


class PhoenixFirebox(Strict):
    width: Value
    below_grate: Value
    above_grate: Value
    wall: Value
    inlet_width: Value
    inlet_length: Value
    material: Value


class PhoenixGrate(Strict):
    bar_width: Value
    bar_thickness: Value
    pitch: Value
    material: Value


class PhoenixDoor(Strict):
    side: Value  # "left" | "right" | "front"
    width: Value
    height: Value
    spy_diameter: Value
    material: Value


class PhoenixExit(Strict):
    width: Value
    height: Value


class PhoenixChimney(Strict):
    width: Value
    depth: Value
    height: Value  # top above chamber floor (z = 0)
    wall: Value
    material: Value
    damper_thickness: Value
    damper_material: Value


class PhoenixSetting(Strict):
    shelf_width: Value
    shelf_depth: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value


class PhoenixFrame(Strict):
    angle: Value


class PhoenixShell(Strict):
    brick_emissivity: Value


class PhoenixPrinted(Strict):
    volume: Value | None = None
    chimney_section: Value | None = None
    chimney_height: Value | None = None


class PhoenixKiln(Resolved):
    """Under-floor Roman-arched firebox wood kiln (Portland & New Hampshire Phoenix types)."""

    kind: Literal["phoenix"]
    brick: BrickModule
    chamber: PhoenixChamber
    arch: PhoenixArch
    floor: PhoenixFloor
    firebox: PhoenixFirebox
    grate: PhoenixGrate
    door: PhoenixDoor
    exit: PhoenixExit
    chimney: PhoenixChimney
    setting: PhoenixSetting
    frame: PhoenixFrame
    fire: WoodFire
    shell: PhoenixShell
    load: Load
    site: Site
    rating: Rating
    printed: PhoenixPrinted = Field(default_factory=PhoenixPrinted)


@dataclass(frozen=True)
class PhoenixGeometry:
    """Validated metres and counts for a Phoenix-style wood kiln."""

    brick_length: float
    brick_width: float
    brick_thickness: float
    width: float
    depth: float
    height: float
    wall: float
    arch_rise: float
    arch_thickness: float
    floor_thickness: float
    fb_width: float
    below_grate: float
    above_grate: float
    fb_wall: float
    inlet_width: float
    inlet_length: float
    bar_width: float
    bar_thickness: float
    bar_pitch: float
    door_side: Literal["left", "right", "front"]
    door_width: float
    door_height: float
    spy_diameter: float
    exit_width: float
    exit_height: float
    chimney_width: float
    chimney_depth: float
    chimney_height: float
    chimney_wall: float
    damper_thickness: float
    shelf_width: float
    shelf_depth: float
    shelf_thickness: float
    tiers: int
    post_size: float
    frame_angle: str

    @classmethod
    def of(cls, kiln: PhoenixKiln) -> PhoenixGeometry:
        b = kiln.brick
        bl, bw, bt = b.length.metres(), b.width.metres(), b.thickness.metres()
        c, a, fl = kiln.chamber, kiln.arch, kiln.floor
        fb, gr, d = kiln.firebox, kiln.grate, kiln.door
        ex, ch, st = kiln.exit, kiln.chimney, kiln.setting
        side_txt = d.side.text()
        if side_txt not in ("left", "right", "front"):
            raise ValueError(f"door.side must be 'left', 'right', or 'front'; got {side_txt!r}")
        door_side: Literal["left", "right", "front"] = (
            "left" if side_txt == "left" else ("right" if side_txt == "right" else "front")
        )
        g = cls(
            brick_length=bl,
            brick_width=bw,
            brick_thickness=bt,
            width=c.width.metres(),
            depth=c.depth.metres(),
            height=c.height.metres(),
            wall=c.wall.metres(),
            arch_rise=a.rise.metres(),
            arch_thickness=a.thickness.metres(),
            floor_thickness=fl.thickness.metres(),
            fb_width=fb.width.metres(),
            below_grate=fb.below_grate.metres(),
            above_grate=fb.above_grate.metres(),
            fb_wall=fb.wall.metres(),
            inlet_width=fb.inlet_width.metres(),
            inlet_length=fb.inlet_length.metres(),
            bar_width=gr.bar_width.metres(),
            bar_thickness=gr.bar_thickness.metres(),
            bar_pitch=gr.pitch.metres(),
            door_side=door_side,
            door_width=d.width.metres(),
            door_height=d.height.metres(),
            spy_diameter=d.spy_diameter.metres(),
            exit_width=ex.width.metres(),
            exit_height=ex.height.metres(),
            chimney_width=ch.width.metres(),
            chimney_depth=ch.depth.metres(),
            chimney_height=ch.height.metres(),
            chimney_wall=ch.wall.metres(),
            damper_thickness=ch.damper_thickness.metres(),
            shelf_width=st.shelf_width.metres(),
            shelf_depth=st.shelf_depth.metres(),
            shelf_thickness=st.shelf_thickness.metres(),
            tiers=st.tiers.count(),
            post_size=st.post_size.metres(),
            frame_angle=kiln.frame.angle.text(),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        if min(self.brick_length, self.brick_width, self.brick_thickness) <= 0:
            raise ValueError("brick module sizes must be positive")
        if min(self.width, self.depth, self.height, self.wall) <= 0:
            raise ValueError("chamber width, depth, height, and wall must be positive")
        if min(self.arch_rise, self.arch_thickness, self.floor_thickness) <= 0:
            raise ValueError("arch rise/thickness and floor thickness must be positive")
        if self.above_grate < self.fb_width / 2 - laid.HAIR:
            raise ValueError("Roman firebox crown radius exceeds space above grate")
        if self.below_grate <= self.bar_thickness + 0.01 or self.fb_wall <= 0:
            raise ValueError("firebox below-grate height must clear grate bars")
        if not 0 < self.inlet_width <= self.width or not 0 < self.inlet_length < self.depth:
            raise ValueError("inlet flue must fit inside chamber floor front")
        if not 0 < self.bar_width < self.bar_pitch or self.bar_thickness <= 0:
            raise ValueError("grate bar width must be less than grate pitch")
        door_span = self.width if self.door_side == "front" else self.depth
        if (
            not 0 < self.door_width < door_span - laid.HAIR
            or not 0 < self.door_height <= self.height
        ):
            raise ValueError("door must fit cleanly inside its host wall below springing")
        if not 0 < self.spy_diameter < min(self.door_width, self.door_height) / 2:
            raise ValueError("door spy hole must fit inside door")
        if (
            not 0 < self.exit_width <= min(self.width, self.chimney_width) + laid.HAIR
            or not 0 < self.exit_height <= self.height
        ):
            raise ValueError("exit flue must fit inside back wall and chimney")
        if (
            min(self.chimney_width, self.chimney_depth, self.chimney_wall, self.damper_thickness)
            <= 0
        ):
            raise ValueError("chimney dimensions and damper thickness must be positive")
        if self.chimney_height <= self.exit_height + laid.HAIR:
            raise ValueError("chimney height must exceed exit flue height")
        if (
            self.tiers < 1
            or min(self.shelf_width, self.shelf_depth, self.shelf_thickness, self.post_size) <= 0
        ):
            raise ValueError("setting dimensions and tier count must be positive")
        if (
            self.shelf_width > self.width + laid.HAIR
            or self.inlet_length + self.shelf_depth > self.depth + laid.HAIR
        ):
            raise ValueError("setting shelves must clear front inlet flue and chamber walls")

    @property
    def outside_width(self) -> float:
        return self.width + 2 * self.wall

    @property
    def body_depth(self) -> float:
        return self.depth + 2 * self.wall

    @property
    def overall_depth(self) -> float:
        return self.body_depth + self.chimney_depth + self.chimney_wall

    @property
    def arch_curve(self) -> Curve:
        return Curve(self.depth, self.height, self.arch_rise)

    @property
    def crown(self) -> float:
        return self.height + self.arch_rise

    @property
    def top(self) -> float:
        return self.crown + self.arch_thickness

    @property
    def firebox_top(self) -> float:
        return -self.floor_thickness

    @property
    def grate_top(self) -> float:
        return self.firebox_top - self.above_grate

    @property
    def pit_floor(self) -> float:
        return self.grate_top - self.below_grate

    @property
    def chimney_y0(self) -> float:
        return self.depth + self.wall

    @property
    def chimney_y1(self) -> float:
        return self.chimney_y0 + self.chimney_depth

    @property
    def chimney_back(self) -> float:
        return self.chimney_y1 + self.chimney_wall

    @property
    def firebox_length(self) -> float:
        """Internal tunnel length along +y from chamber front (0) to mouth at chimney back."""
        return self.chimney_back

    @property
    def ext_half_width(self) -> float:
        """Half-width of firebox & chimney plinth behind chamber back wall."""
        return max(self.fb_width / 2 + self.fb_wall, self.chimney_width / 2 + self.chimney_wall)

    @property
    def grate_bars(self) -> int:
        run = self.chimney_y1 - max(self.inlet_length * 0.4, 0.08)
        return max(2, int(run // self.bar_pitch))

    @property
    def chamber_volume(self) -> float:
        return (self.height * self.depth + self.arch_curve.segment_area) * self.width

    @property
    def inlet_area(self) -> float:
        return self.inlet_width * self.inlet_length

    @property
    def exit_area(self) -> float:
        return self.exit_width * self.exit_height

    @property
    def chimney_area(self) -> float:
        return self.chimney_width * self.chimney_depth


PhoenixSolid = Solid[PhoenixGeometry]


def _arch_steps(g: PhoenixGeometry) -> int:
    c = g.arch_curve
    ro = c.radius + g.arch_thickness
    n = max(7, math.ceil(2 * c.half_angle * ro / ARCH_VOUS_TARGET_M))
    return n if n % 2 == 1 else n + 1


def _roman_tunnel(g: PhoenixGeometry) -> bd.Part:
    """Roman-arched sub-floor firebox tunnel cutter from y = 0 out through rear stoking mouth."""
    r = g.fb_width / 2
    z_spr = g.firebox_top - r
    pts: list[tuple[float, float]] = [(-r, g.pit_floor - 0.02), (r, g.pit_floor - 0.02), (r, z_spr)]
    steps = 16
    for i in range(1, steps):
        theta = math.pi * i / steps
        pts.append((r * math.cos(theta), z_spr + r * math.sin(theta)))
    pts.append((-r, z_spr))
    return profile(pts, 0.0, g.chimney_back + 0.05)


def _firebox_and_floor_parts(kiln: PhoenixKiln, g: PhoenixGeometry) -> list[KilnPart]:
    """Coursed sub-floor Roman firebox, grate bars, and perforated chamber floor."""
    parts: list[KilnPart] = []
    fb_mat = kiln.firebox.material.text()
    fl_mat = kiln.floor.material.text()
    gr_mat = kiln.grate.material.text()
    hw = g.outside_width / 2
    ehw = g.ext_half_width
    tunnel = _roman_tunnel(g)

    # Under-chamber firebox piers/housing (-wall .. depth+wall)
    parts.extend(
        laid.coursed_wall_parts(
            "firebox base",
            "firebox",
            fb_mat,
            (-hw, -g.wall, g.pit_floor),
            (hw, g.chimney_y0, g.firebox_top),
            "y",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=(tunnel,),
        )
    )
    # Rear firebox extension under chimney (depth+wall .. chimney_back), full height up to z=0
    parts.extend(
        laid.coursed_wall_parts(
            "firebox mouth block",
            "chimney-base",
            fb_mat,
            (-ehw, g.chimney_y0, g.pit_floor),
            (ehw, g.chimney_back, 0.0),
            "y",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=(tunnel,),
            stagger=1,
        )
    )

    # Grate bars spanning exact tunnel width so ends touch both vertical firebox walls cleanly
    y_g0 = max(g.inlet_length * 0.4, 0.08)
    for idx in range(g.grate_bars):
        yc = y_g0 + (idx + 0.5) * g.bar_pitch
        if yc + g.bar_width / 2 >= g.chimney_back - 0.04:
            continue
        bar = box(
            (-g.fb_width / 2, yc - g.bar_width / 2, g.grate_top - g.bar_thickness),
            (g.fb_width / 2, yc + g.bar_width / 2, g.grate_top),
        )
        parts.append(KilnPart(f"grate bar {idx + 1}", "grate", gr_mat, bar))

    # Chamber floor slab courses (-floor_thickness .. 0) with front INLET FLUE cut cleanly
    inlet_cut = box(
        (-g.inlet_width / 2, 0.0, g.firebox_top - 0.02),
        (g.inlet_width / 2, g.inlet_length, 0.02),
    )
    parts.extend(
        laid.coursed_wall_parts(
            "chamber floor",
            "floor",
            fl_mat,
            (-hw, -g.wall, g.firebox_top),
            (hw, g.chimney_y0, 0.0),
            "x",
            brick_length=g.brick_length,
            course_height=min(g.brick_thickness, g.floor_thickness),
            cutters=(inlet_cut,),
        )
    )
    return parts


def _gable_mask(g: PhoenixGeometry, x0: float, x1: float) -> bd.Part:
    c = g.arch_curve
    half = c.half_angle
    steps = _arch_steps(g)
    y_mid = g.depth / 2
    pts = [(0.0, 0.0), (g.depth, 0.0)]
    for i in range(steps + 1):
        theta = half - 2 * half * i / steps
        pts.append((y_mid + c.radius * math.sin(theta), c.centre + c.radius * math.cos(theta)))
    return along_profile(pts, x0, x1)


def _wall_and_door_parts(kiln: PhoenixKiln, g: PhoenixGeometry) -> list[KilnPart]:
    """Coursed chamber front, back (with exit flue), side gables, bricked door & spy plug."""
    parts: list[KilnPart] = []
    w_mat = kiln.chamber.material.text()
    d_mat = kiln.door.material.text()
    hw = g.outside_width / 2
    hi = g.width / 2

    # Door cutter box
    if g.door_side == "front":
        d_cut = box(
            (-g.door_width / 2, -g.wall - 0.02, 0.0), (g.door_width / 2, 0.02, g.door_height)
        )
        door_lo = (-g.door_width / 2, -g.wall, 0.0)
        door_hi = (g.door_width / 2, 0.0, g.door_height)
        door_axis: laid.Axis = "x"
        spy_origin = (0.0, -g.wall - 0.02, g.door_height * 0.65)
        spy_axis = (0.0, 1.0, 0.0)
        spy_len = g.wall + 0.04
        plug_origin = (0.0, -g.wall, g.door_height * 0.65)
        plug_len = g.wall
    else:
        sign = -1.0 if g.door_side == "left" else 1.0
        x0, x1 = sorted((sign * hi, sign * hw))
        yc = g.depth / 2
        d_cut = box(
            (x0 - 0.02, yc - g.door_width / 2, 0.0),
            (x1 + 0.02, yc + g.door_width / 2, g.door_height),
        )
        door_lo = (x0, yc - g.door_width / 2, 0.0)
        door_hi = (x1, yc + g.door_width / 2, g.door_height)
        door_axis = "y"
        spy_origin = (x0 - 0.02, yc, g.door_height * 0.65)
        spy_axis = (1.0, 0.0, 0.0)
        spy_len = g.wall + 0.04
        plug_origin = (x0, yc, g.door_height * 0.65)
        plug_len = g.wall

    exit_cut = box(
        (-g.exit_width / 2, g.depth - 0.02, 0.0),
        (g.exit_width / 2, g.chimney_y0 + 0.02, g.exit_height),
    )

    parts.extend(
        laid.coursed_wall_parts(
            "front wall",
            "wall",
            w_mat,
            (-hw, -g.wall, 0.0),
            (hw, 0.0, g.height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=(d_cut,) if g.door_side == "front" else (),
        )
    )
    parts.extend(
        laid.coursed_wall_parts(
            "back wall",
            "wall",
            w_mat,
            (-hw, g.depth, 0.0),
            (hw, g.chimney_y0, g.height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=(exit_cut,),
        )
    )

    for s_name, sx0, sx1, is_host in (
        ("left wall", -hw, -hi, g.door_side == "left"),
        ("right wall", hi, hw, g.door_side == "right"),
    ):
        mask = _gable_mask(g, sx0 - 0.01, sx1 + 0.01)
        parts.extend(
            laid.coursed_wall_parts(
                s_name,
                "wall",
                w_mat,
                (sx0, 0.0, 0.0),
                (sx1, g.depth, g.crown),
                "y",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=(d_cut,) if is_host else (),
                mask=mask,
                stagger=1,
            )
        )

    spy_cut = cylinder_at(spy_origin, spy_axis, g.spy_diameter / 2, spy_len)
    parts.extend(
        laid.coursed_wall_parts(
            "door",
            "door",
            d_mat,
            door_lo,
            door_hi,
            door_axis,
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=(spy_cut,),
            stagger=1,
        )
    )
    plug = cylinder_at(plug_origin, spy_axis, g.spy_diameter / 2, plug_len)
    parts.append(KilnPart("door spy plug", "plug", d_mat, plug))
    return parts


def _arch_parts(kiln: PhoenixKiln, g: PhoenixGeometry) -> list[KilnPart]:
    """Longitudinal radial voussoirs + front/back skewbacks spanning ``0..depth``."""
    c = g.arch_curve
    half = c.half_angle
    ext0, ext1 = -g.outside_width / 2, g.outside_width / 2
    arch_mat = kiln.arch.material.text()
    n_vous = _arch_steps(g)
    dtheta = 2 * half / n_vous
    ri = c.radius
    ro = ri + g.arch_thickness
    mid_y = g.depth / 2
    parts: list[KilnPart] = []

    y_out_off = ro * math.sin(half)
    z_out = c.centre + ro * math.cos(half)
    outer_edge = g.depth / 2 + g.wall
    trim = (
        box((ext0 - 0.01, -g.wall, g.height - 0.01), (ext1 + 0.01, g.chimney_y0, g.top + 0.01))
        if y_out_off > outer_edge + laid.HAIR
        else None
    )
    for i in range(n_vous):
        t0 = -half + i * dtheta
        t1 = -half + (i + 1) * dtheta
        pts = [
            (mid_y + ri * math.sin(t0), c.centre + ri * math.cos(t0)),
            (mid_y + ri * math.sin(t1), c.centre + ri * math.cos(t1)),
            (mid_y + ro * math.sin(t1), c.centre + ro * math.cos(t1)),
            (mid_y + ro * math.sin(t0), c.centre + ro * math.cos(t0)),
        ]
        vous = along_profile(pts, ext0, ext1)
        if trim is not None:
            vous = common(vous, trim)
        parts.append(KilnPart(f"arch v{i + 1}", "arch", arch_mat, vous))

    # Skewbacks bearing squarely on front & back wall tops up to arch extrados
    if outer_edge > y_out_off + laid.HAIR:
        for side, name in ((-1, "front skewback"), (1, "back skewback")):
            pts = [
                (mid_y + side * (g.depth / 2), g.height),
                (mid_y + side * y_out_off, z_out),
                (mid_y + side * outer_edge, z_out),
                (mid_y + side * outer_edge, g.height),
            ]
            parts.append(KilnPart(name, "skewback", arch_mat, along_profile(pts, ext0, ext1)))
    return parts


def _chimney_and_setting_parts(kiln: PhoenixKiln, g: PhoenixGeometry) -> list[KilnPart]:
    """Coursed chimney shaft behind back wall, top slide damper, and shelves/posts."""
    parts: list[KilnPart] = []
    ch_mat = kiln.chimney.material.text()
    dm_mat = kiln.chimney.damper_material.text()
    cw2 = g.chimney_width / 2
    cw_out = cw2 + g.chimney_wall
    cy0, cy1, cy_b = g.chimney_y0, g.chimney_y1, g.chimney_back
    bore = box((-cw2, cy0, -0.02), (cw2, cy1, g.chimney_height + 0.02))
    parts.extend(
        laid.coursed_wall_parts(
            "chimney",
            "chimney",
            ch_mat,
            (-cw_out, cy0, 0.0),
            (cw_out, cy_b, g.chimney_height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=(bore,),
        )
    )
    # Refractory top slide damper resting on chimney top, slid partially open toward -x
    damper = box(
        (-cw_out, cy0 - 0.01, g.chimney_height),
        (-cw2 + g.chimney_width * 0.35, cy_b + 0.01, g.chimney_height + g.damper_thickness),
    )
    parts.append(KilnPart("top damper", "damper", dm_mat, damper))

    # Setting posts & shelves cleanly placed behind the front inlet flue
    sy0 = g.inlet_length + (g.depth - g.inlet_length - g.shelf_depth) / 2
    sx0 = -g.shelf_width / 2
    ps = g.post_size
    tier_clear = max(
        0.10,
        (g.height - g.tiers * g.shelf_thickness - 0.05) / g.tiers,
    )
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
                    box((px, py, z), (px + ps, py + ps, z + tier_clear)),
                )
            )
        parts.append(
            KilnPart(
                f"shelf {tier}",
                "shelf",
                kiln.floor.material.text(),
                box(
                    (sx0, sy0, z + tier_clear),
                    (sx0 + g.shelf_width, sy0 + g.shelf_depth, z + tier_clear + g.shelf_thickness),
                ),
            )
        )
        z += tier_clear + g.shelf_thickness
    return parts


def frame_members(g: PhoenixGeometry) -> tuple[Member, ...]:
    """External steel angle uprights at the chamber's four corners + top tie rails."""
    sec = angle(g.frame_angle)
    hw = g.outside_width / 2
    y0, y1 = -g.wall, g.chimney_y0
    z0, z1 = g.pit_floor, g.top
    h = z1 - z0
    ch_out = g.chimney_width / 2 + g.chimney_wall
    out = [
        Member("front left upright", "upright", sec, (-hw, y0, z0), "z", h, (-1, -1)),
        Member("front right upright", "upright", sec, (hw, y0, z0), "z", h, (1, -1)),
        Member("back left upright", "upright", sec, (-hw, y1, z0), "z", h, (-1, 1)),
        Member("back right upright", "upright", sec, (hw, y1, z0), "z", h, (1, 1)),
        Member("front top rail", "top rail", sec, (-hw, y0, z1), "x", g.outside_width, (-1, 1)),
        Member("left top rail", "top rail", sec, (-hw, y0, z1), "y", g.body_depth, (-1, 1)),
        Member("right top rail", "top rail", sec, (hw, y0, z1), "y", g.body_depth, (1, 1)),
    ]
    if hw - ch_out > 0.04:
        out.append(
            Member("back left rail", "top rail", sec, (-hw, y1, z1), "x", hw - ch_out, (1, 1))
        )
        out.append(
            Member("back right rail", "top rail", sec, (ch_out, y1, z1), "x", hw - ch_out, (1, 1))
        )
    return tuple(out)


def build(kiln: PhoenixKiln) -> PhoenixSolid:
    """Build the brick-by-brick OpenCascade solid of a Phoenix wood kiln."""
    g = PhoenixGeometry.of(kiln)
    parts: list[KilnPart] = [
        *_firebox_and_floor_parts(kiln, g),
        *_wall_and_door_parts(kiln, g),
        *_arch_parts(kiln, g),
        *_chimney_and_setting_parts(kiln, g),
        *(KilnPart(m.name, "steel", ANGLE_IRON, m.solid) for m in frame_members(g)),
    ]
    return Solid(g, tuple(parts))
