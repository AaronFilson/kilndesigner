"""Brick-by-brick catenary-arch gas kiln geometry and solid builder (Design 3 / schema: 3).

Coordinate frame:
- ``x`` across catenary span at the ware floor (``-width / 2`` left to ``+width / 2`` right)
- ``y`` along draft (``0`` inside front end wall to ``depth`` inside back end wall)
- ``z`` vertical from ware floor top (``0`` up to inside crown ``height``)
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import build123d as bd

from kilndesigner.catenary import CatenaryCurve
from kilndesigner.resolved import laid
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.plumbing import PlumbingConfig, PlumbingTopology, plumbing_parts
from kilndesigner.resolved.solid import KilnPart, Solid, box, less, profile

ARCH_STEP_TARGET_M = 0.065


def inside_half_width(curve: CatenaryCurve, z: float) -> float:
    """Inside half-width of ``curve`` at height ``z`` above the floor."""
    if z <= 0.0:
        return curve.span / 2
    if z >= curve.height:
        return 0.0
    a = curve.a
    return a * math.acosh((curve.height + a - z) / a)


def _wall_shape(
    thickness: float, brick_len: float, brick_wid: float, course_h: float
) -> laid.Shape:
    if abs(thickness - brick_len) < 1e-4:
        return laid.Shape(f"{thickness / laid.IN:g} in header", brick_wid, thickness, course_h)
    return laid.Shape(f"{thickness / laid.IN:g} in wall brick", brick_len, thickness, course_h)


def _laid_parts(bricks: Sequence[laid.Brick], kind: str) -> list[KilnPart]:
    return [KilnPart(p.name, kind, p.material, p.solid) for p in laid.parts(bricks)]


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class Chamber(Strict):
    width: Value
    depth: Value
    height: Value


class CatArch(Strict):
    thickness: Value
    rings: Value
    backup: Value
    material: Value
    backup_material: Value | None = None


class EndWalls(Strict):
    thickness: Value
    backup: Value
    material: Value
    backup_material: Value | None = None


class Floor(Strict):
    thickness: Value
    backup: Value
    material: Value
    backup_material: Value | None = None


class Door(Strict):
    width: Value
    height: Value
    thickness: Value
    material: Value


class Ports(Strict):
    burner_count: Value
    port_width: Value
    port_height: Value
    port_z: Value
    in_door: Value
    port_spacing: Value | None = None
    spy_count: Value | None = None
    spy_diameter: Value | None = None


class Exits(Strict):
    count: Value
    width: Value
    height: Value


class Chimney(Strict):
    box_depth: Value
    box_height: Value
    width: Value
    depth: Value
    height: Value
    wall: Value
    material: Value
    damper_thickness: Value
    damper_material: Value


class Burners(Strict):
    fuel: Value
    air_ratio: Value
    model: Value | None = None
    rating_each: Value | None = None
    firing_rate: Value | None = None


class Setting(Strict):
    width: Value
    depth: Value
    height: Value


class Shell(Strict):
    brick_emissivity: Value
    overcoat_emissivity: Value | None = None


class Printed(Strict):
    volume: Value | None = None
    outside_width: Value | None = None
    outside_depth: Value | None = None
    chimney_section: Value | None = None
    exit_area: Value | None = None
    gas_input: Value | None = None
    firing_hours: Value | None = None


class CatenaryKiln(Resolved):
    kind: Literal["catenary"]
    brick: BrickModule
    chamber: Chamber
    arch: CatArch
    end_walls: EndWalls
    floor: Floor
    door: Door
    ports: Ports
    exits: Exits
    chimney: Chimney
    burners: Burners
    setting: Setting
    shell: Shell
    load: Load
    site: Site
    rating: Rating
    plumbing: PlumbingConfig | None = None
    printed: Printed = Printed()


@dataclass(frozen=True)
class CatenaryGeometry:
    """Computed metres and counts for a catenary gas kiln."""

    brick_length: float
    brick_width: float
    brick_thickness: float
    width: float
    depth: float
    height: float
    arch_thickness: float
    arch_rings: int
    arch_backup: float
    end_wall: float
    end_backup: float
    floor: float
    floor_backup: float
    door_width: float
    door_height: float
    door_thickness: float
    burner_count: int
    port_width: float
    port_height: float
    port_z: float
    ports_in_door: bool
    port_spacing: float | None
    spy_count: int
    spy_diameter: float
    exits_count: int
    exit_width: float
    exit_height: float
    box_depth: float
    box_height: float
    chimney_width: float
    chimney_depth: float
    chimney_height: float
    chimney_wall: float
    damper_thickness: float
    setting_width: float
    setting_depth: float
    setting_height: float

    @staticmethod
    def of(kiln: CatenaryKiln) -> CatenaryGeometry:
        b = kiln.brick
        bl, bw, bt = b.length.metres(), b.width.metres(), b.thickness.metres()
        if min(bl, bw, bt) <= 0:
            raise ValueError("brick module sizes must be positive")
        c, a, ew, fl = kiln.chamber, kiln.arch, kiln.end_walls, kiln.floor
        width, depth, height = c.width.metres(), c.depth.metres(), c.height.metres()
        if min(width, depth, height) <= 0:
            raise ValueError("chamber width, depth, and height must be positive")
        arch_t, rings, arch_bak = a.thickness.metres(), a.rings.count(), a.backup.metres()
        if arch_t <= 0 or rings not in (1, 2) or arch_bak < 0:
            raise ValueError("arch.thickness must be positive and arch.rings must be 1 or 2")
        if arch_bak > 0 and a.backup_material is None:
            raise ValueError("arch.backup_material is required when arch.backup > 0")
        end_w, end_bak = ew.thickness.metres(), ew.backup.metres()
        if end_w <= 0 or end_bak < 0:
            raise ValueError("end_walls.thickness must be positive")
        if end_bak > 0 and ew.backup_material is None:
            raise ValueError("end_walls.backup_material is required when end_walls.backup > 0")
        fl_t, fl_bak = fl.thickness.metres(), fl.backup.metres()
        if fl_t <= 0 or fl_bak < 0:
            raise ValueError("floor.thickness must be positive")
        if fl_bak > 0 and fl.backup_material is None:
            raise ValueError("floor.backup_material is required when floor.backup > 0")

        curve = CatenaryCurve(width, height)
        d = kiln.door
        dw, dh, dt = d.width.metres(), d.height.metres(), d.thickness.metres()
        if min(dw, dh, dt) <= 0:
            raise ValueError("door dimensions must be positive")
        if dh >= height - 1e-4:
            raise ValueError("door height must stay below inside crown height")
        if dw / 2 >= inside_half_width(curve, dh) - 1e-4:
            raise ValueError(
                f"door half-width ({dw / 2:.3f} m) exceeds catenary half-width "
                f"({inside_half_width(curve, dh):.3f} m) at door height"
            )

        p = kiln.ports
        b_cnt = p.burner_count.count()
        pw, ph, pz = p.port_width.metres(), p.port_height.metres(), p.port_z.metres()
        in_door = bool(p.in_door.count())
        p_sp = None if p.port_spacing is None else p.port_spacing.metres()
        if b_cnt < 1 or min(pw, ph) <= 0 or pz < 0:
            raise ValueError("ports need burner_count >= 1, positive port size, and port_z >= 0")
        if in_door:
            if pz + ph > dh + 1e-6:
                raise ValueError("burner ports extend above door height")
            if p_sp is not None and (p_sp + pw) > dw + 1e-6:
                raise ValueError("burner port spacing exceeds door width")
        elif pz + ph > height - 1e-4:
            raise ValueError("burner ports extend above catenary crown")
        spy_cnt = 0 if p.spy_count is None else p.spy_count.count()
        spy_d = 0.0 if p.spy_diameter is None else p.spy_diameter.metres()

        ex = kiln.exits
        ex_cnt, ex_w, ex_h = ex.count.count(), ex.width.metres(), ex.height.metres()
        if ex_cnt < 1 or min(ex_w, ex_h) <= 0:
            raise ValueError("exits must have count >= 1 and positive size")
        if ex_h >= height - 1e-4:
            raise ValueError("exit flues reach above catenary crown")
        if ex_cnt * ex_w / 2 >= inside_half_width(curve, ex_h) - 1e-4:
            raise ValueError("exit flues do not fit inside catenary back wall width")

        ch = kiln.chimney
        bx_d, bx_h = ch.box_depth.metres(), ch.box_height.metres()
        ch_w, ch_d, ch_h, ch_wall = (
            ch.width.metres(),
            ch.depth.metres(),
            ch.height.metres(),
            ch.wall.metres(),
        )
        dm_t = ch.damper_thickness.metres()
        if bx_d < 0 or min(ch_w, ch_d, ch_h, ch_wall, dm_t) <= 0:
            raise ValueError("chimney dimensions must be positive")
        if bx_d > 0 and bx_h < ex_h:
            raise ValueError("collection box height must clear exit flues")

        s = kiln.setting
        sw, sd, sh = s.width.metres(), s.depth.metres(), s.height.metres()
        if min(sw, sd, sh) <= 0 or sh >= height or sd > depth + 1e-6:
            raise ValueError("setting does not fit inside chamber depth/height")
        if sw / 2 > inside_half_width(curve, sh) + 1e-6:
            raise ValueError("setting corners collide with upper catenary arch")

        return CatenaryGeometry(
            brick_length=bl,
            brick_width=bw,
            brick_thickness=bt,
            width=width,
            depth=depth,
            height=height,
            arch_thickness=arch_t,
            arch_rings=rings,
            arch_backup=arch_bak,
            end_wall=end_w,
            end_backup=end_bak,
            floor=fl_t,
            floor_backup=fl_bak,
            door_width=dw,
            door_height=dh,
            door_thickness=dt,
            burner_count=b_cnt,
            port_width=pw,
            port_height=ph,
            port_z=pz,
            ports_in_door=in_door,
            port_spacing=p_sp,
            spy_count=spy_cnt,
            spy_diameter=spy_d,
            exits_count=ex_cnt,
            exit_width=ex_w,
            exit_height=ex_h,
            box_depth=bx_d,
            box_height=bx_h,
            chimney_width=ch_w,
            chimney_depth=ch_d,
            chimney_height=ch_h,
            chimney_wall=ch_wall,
            damper_thickness=dm_t,
            setting_width=sw,
            setting_depth=sd,
            setting_height=sh,
        )

    @property
    def curve(self) -> CatenaryCurve:
        return CatenaryCurve(self.width, self.height)

    @property
    def total_end_wall(self) -> float:
        return self.end_wall + self.end_backup

    @property
    def arch_total(self) -> float:
        return self.arch_thickness + self.arch_backup

    @property
    def arch_steps(self) -> int:
        n = max(21, min(61, math.ceil(self.curve.arc_length / ARCH_STEP_TARGET_M)))
        return n if n % 2 == 1 else n + 1

    @property
    def outside_width(self) -> float:
        out = offset_pts(self.curve, self.arch_total, self.arch_steps)
        return out[-1][0] - out[0][0]

    @property
    def body_depth(self) -> float:
        return self.depth + 2 * self.total_end_wall

    @property
    def top(self) -> float:
        return self.height + self.arch_total

    @property
    def bottom(self) -> float:
        return -self.floor - self.floor_backup

    @property
    def chamber_volume(self) -> float:
        return self.curve.area * self.depth

    @property
    def setting_volume(self) -> float:
        return self.setting_width * self.setting_depth * self.setting_height

    @property
    def port_centres(self) -> tuple[tuple[float, float], ...]:
        zc = self.port_z + self.port_height / 2
        if self.burner_count == 2 and self.port_spacing is not None:
            dx = self.port_spacing / 2
            return ((-dx, zc), (dx, zc))
        span = self.door_width if self.ports_in_door else self.width * 0.8
        pitch = span / self.burner_count
        return tuple((-span / 2 + (i + 0.5) * pitch, zc) for i in range(self.burner_count))

    @property
    def port_area(self) -> float:
        return self.burner_count * self.port_width * self.port_height

    @property
    def exit_centres(self) -> tuple[float, ...]:
        span = min(self.width * 0.85, 2 * inside_half_width(self.curve, self.exit_height) - 0.04)
        pitch = span / self.exits_count
        return tuple(-span / 2 + (i + 0.5) * pitch for i in range(self.exits_count))

    @property
    def exit_area(self) -> float:
        return self.exits_count * self.exit_width * self.exit_height

    @property
    def chimney_area(self) -> float:
        return self.chimney_width * self.chimney_depth

    @property
    def chimney_y0(self) -> float:
        return self.depth + self.total_end_wall + self.box_depth + self.chimney_wall

    @property
    def chimney_y1(self) -> float:
        return self.chimney_y0 + self.chimney_depth

    @property
    def damper_z(self) -> float:
        return max(self.box_height + 2 * self.brick_thickness, self.height * 0.65)


CatenarySolid = Solid[CatenaryGeometry]


def offset_pts(curve: CatenaryCurve, depth: float, steps: int) -> list[tuple[float, float]]:
    """Outward normal offset points with bottom springings clamped strictly flat at ``z = 0``."""
    pts = list(curve.offset(depth, steps=steps))
    pts[0] = (pts[0][0], 0.0)
    pts[-1] = (pts[-1][0], 0.0)
    return pts


def cut_rect_opening(
    bricks: list[laid.Brick],
    low: laid.Point,
    high: laid.Point,
    material: str,
) -> list[laid.Brick]:
    out = laid.without(bricks, low, high, "x")
    for b in bricks:
        clear = any(
            b.high[k] <= low[k] + laid.HAIR or b.low[k] >= high[k] - laid.HAIR for k in range(3)
        )
        if clear or b.outline is not None:
            continue
        seg0, seg1 = max(b.low[0], low[0]), min(b.high[0], high[0])
        if seg1 - seg0 <= laid.HAIR:
            continue
        if b.low[2] < low[2] - laid.HAIR:
            out.append(
                laid.Brick(
                    b.part,
                    b.course,
                    material,
                    b.shape,
                    (seg0, b.low[1], b.low[2]),
                    (seg1, b.high[1], low[2]),
                    cut=True,
                )
            )
        if b.high[2] > high[2] + laid.HAIR:
            out.append(
                laid.Brick(
                    b.part,
                    b.course,
                    material,
                    b.shape,
                    (seg0, b.low[1], high[2]),
                    (seg1, b.high[1], b.high[2]),
                    cut=True,
                )
            )
    return out


def _trim_to_catenary(
    bricks: Sequence[laid.Brick],
    mask: bd.Part,
    curve: CatenaryCurve,
    part_prefix: str,
    kind: str,
) -> list[KilnPart]:
    """Keep bricks inside the catenary curve intact; trim boundary bricks against ``mask``."""
    plain: list[laid.Brick] = []
    trimmed: list[KilnPart] = []
    t_idx = 0
    for b in bricks:
        hw_top = (
            inside_half_width(curve, b.high[2]) if b.high[2] <= curve.height + laid.HAIR else -1.0
        )
        if max(abs(b.low[0]), abs(b.high[0])) <= hw_top - laid.HAIR:
            plain.append(b)
            continue
        raw = box(b.low, b.high)
        piece = raw & mask
        if isinstance(piece, bd.Part) and piece.volume > 10.0:
            t_idx += 1
            trimmed.append(KilnPart(f"{part_prefix} edge {t_idx}", kind, b.material, piece))
    return _laid_parts(plain, kind) + trimmed


def _cap_top(bricks: list[laid.Brick], z_top: float) -> list[laid.Brick]:
    out: list[laid.Brick] = []
    for b in bricks:
        if b.low[2] >= z_top - laid.HAIR:
            continue
        if b.high[2] > z_top + laid.HAIR:
            out.append(
                laid.Brick(
                    b.part,
                    b.course,
                    b.material,
                    b.shape,
                    b.low,
                    (b.high[0], b.high[1], z_top),
                    cut=True,
                )
            )
        else:
            out.append(b)
    return out


def _chimney_parts(kiln: CatenaryKiln, g: CatenaryGeometry) -> list[KilnPart]:
    parts: list[KilnPart] = []
    ch_mat = kiln.chimney.material.text()
    dm_mat = kiln.chimney.damper_material.text()
    y_back = g.depth + g.total_end_wall
    if g.box_depth > laid.HAIR:
        hw_in = max(
            g.chimney_width / 2 + 0.05,
            max(abs(x) for x in g.exit_centres) + g.exit_width / 2 + 0.02,
        )
        hw_out = hw_in + g.total_end_wall
        y_box_in = y_back + g.box_depth
        y_box_out = y_box_in + g.chimney_wall
        parts.append(
            KilnPart(
                "collection box floor",
                "base",
                ch_mat,
                box((-hw_out, y_back, -g.floor), (hw_out, y_box_out, 0.0)),
            )
        )
        parts.append(
            KilnPart(
                "collection box left",
                "chimney-base",
                ch_mat,
                box((-hw_out, y_back, 0.0), (-hw_in, y_box_out, g.box_height)),
            )
        )
        parts.append(
            KilnPart(
                "collection box right",
                "chimney-base",
                ch_mat,
                box((hw_in, y_back, 0.0), (hw_out, y_box_out, g.box_height)),
            )
        )
        parts.append(
            KilnPart(
                "collection box back",
                "chimney-base",
                ch_mat,
                box((-hw_in, y_box_in, 0.0), (hw_in, y_box_out, g.box_height)),
            )
        )
        cap_slab = box(
            (-hw_out, y_back, g.box_height), (hw_out, y_box_out, g.box_height + g.brick_thickness)
        )
        bore = box(
            (-g.chimney_width / 2, g.chimney_y0, g.box_height - 0.01),
            (g.chimney_width / 2, g.chimney_y1, g.box_height + g.brick_thickness + 0.01),
        )
        parts.append(KilnPart("collection box cap", "cap", ch_mat, less(cap_slab, bore)))
        shaft_z0 = g.box_height + g.brick_thickness
    else:
        shaft_z0 = 0.0

    cw2 = g.chimney_width / 2
    cw_out = cw2 + g.chimney_wall
    cy0, cy1 = g.chimney_y0, g.chimney_y1
    cy_f, cy_b = cy0 - g.chimney_wall, cy1 + g.chimney_wall
    shaft = less(
        box((-cw_out, cy_f, shaft_z0), (cw_out, cy_b, g.chimney_height)),
        box((-cw2, cy0, shaft_z0 - 0.01), (cw2, cy1, g.chimney_height + 0.01)),
    )
    dz0 = g.damper_z
    dz1 = dz0 + g.damper_thickness
    slot = box(
        (-cw2 - g.chimney_wall / 2, cy0 - 0.01, dz0), (cw2 + g.chimney_wall / 2, cy_b + 0.01, dz1)
    )
    parts.append(KilnPart("chimney stack", "chimney", ch_mat, less(shaft, slot)))
    parts.append(
        KilnPart(
            "damper",
            "damper",
            dm_mat,
            box(
                (-cw2 - g.chimney_wall / 2, cy_b, dz0),
                (cw2 + g.chimney_wall / 2, cy_b + g.chimney_depth + g.chimney_wall, dz1),
            ),
        )
    )
    return parts


def build(kiln: CatenaryKiln) -> CatenarySolid:
    """Build the brick-by-brick catenary vault, floor, end walls, door, and chimney."""
    g = CatenaryGeometry.of(kiln)
    curve = g.curve
    n_arch = g.arch_steps
    y0_body = -g.total_end_wall
    y1_body = g.depth + g.total_end_wall
    parts: list[KilnPart] = []

    # 1. Catenary vault rings + optional blanket backup
    p_in = offset_pts(curve, 0.0, n_arch)
    arch_mat = kiln.arch.material.text()
    ring_t = g.arch_thickness / g.arch_rings
    for r_idx in range(g.arch_rings):
        p_lo = offset_pts(curve, r_idx * ring_t, n_arch)
        p_hi = offset_pts(curve, (r_idx + 1) * ring_t, n_arch)
        for i in range(n_arch):
            quad = [p_lo[i], p_lo[i + 1], p_hi[i + 1], p_hi[i]]
            parts.append(
                KilnPart(
                    f"arch ring{r_idx + 1} v{i + 1}",
                    "arch",
                    arch_mat,
                    profile(quad, y0_body, y1_body),
                )
            )
    if g.arch_backup > laid.HAIR:
        assert kiln.arch.backup_material is not None
        bak_mat = kiln.arch.backup_material.text()
        p_lo = offset_pts(curve, g.arch_thickness, n_arch)
        p_hi = offset_pts(curve, g.arch_total, n_arch)
        for i in range(n_arch):
            quad = [p_lo[i], p_lo[i + 1], p_hi[i + 1], p_hi[i]]
            parts.append(
                KilnPart(
                    f"arch backup {i + 1}", "arch-backup", bak_mat, profile(quad, y0_body, y1_body)
                )
            )

    # 2. Floor slab (+ backup) across full outer arch footprint
    p_foot = offset_pts(curve, g.arch_total, n_arch)
    fl_x0, fl_x1 = p_foot[0][0], p_foot[-1][0]
    parts.append(
        KilnPart(
            "ware floor",
            "floor",
            kiln.floor.material.text(),
            box((fl_x0, y0_body, -g.floor), (fl_x1, y1_body, 0.0)),
        )
    )
    if g.floor_backup > laid.HAIR:
        assert kiln.floor.backup_material is not None
        parts.append(
            KilnPart(
                "floor backup",
                "floor-backup",
                kiln.floor.backup_material.text(),
                box((fl_x0, y0_body, -g.floor - g.floor_backup), (fl_x1, y1_body, -g.floor)),
            )
        )

    # 3. Front & back coursed end walls trimmed identically against p_in intrados mask
    end_courses = max(1, math.ceil(g.height / g.brick_thickness))
    ew_mat = kiln.end_walls.material.text()
    ew_shape = _wall_shape(g.end_wall, g.brick_length, g.brick_width, g.brick_thickness)
    front_hot = laid.wall_courses(
        "front-wall",
        end_courses,
        ew_mat,
        "x",
        -g.width / 2,
        g.width / 2,
        -g.end_wall,
        0.0,
        shape=ew_shape,
    )
    front_hot = cut_rect_opening(
        front_hot,
        (-g.door_width / 2, -g.total_end_wall - 0.1, 0.0),
        (g.door_width / 2, 0.1, g.door_height),
        ew_mat,
    )
    if not g.ports_in_door:
        for px, pzc in g.port_centres:
            front_hot = cut_rect_opening(
                front_hot,
                (px - g.port_width / 2, -g.total_end_wall - 0.1, pzc - g.port_height / 2),
                (px + g.port_width / 2, 0.1, pzc + g.port_height / 2),
                ew_mat,
            )
    parts += _trim_to_catenary(front_hot, profile(p_in, -g.end_wall, 0.0), curve, "front", "wall")

    back_hot = laid.wall_courses(
        "back-wall",
        end_courses,
        ew_mat,
        "x",
        -g.width / 2,
        g.width / 2,
        g.depth,
        0.0,
        shape=ew_shape,
    )
    for ex in g.exit_centres:
        back_hot = cut_rect_opening(
            back_hot,
            (ex - g.exit_width / 2, g.depth - 0.1, 0.0),
            (ex + g.exit_width / 2, g.depth + g.total_end_wall + 0.1, g.exit_height),
            ew_mat,
        )
    parts += _trim_to_catenary(
        back_hot, profile(p_in, g.depth, g.depth + g.end_wall), curve, "back", "wall"
    )

    if g.end_backup > laid.HAIR and kiln.end_walls.backup_material is not None:
        eb_mat = kiln.end_walls.backup_material.text()
        eb_shape = _wall_shape(g.end_backup, g.brick_length, g.brick_width, g.brick_thickness)
        front_bak = laid.wall_courses(
            "front-bak",
            end_courses,
            eb_mat,
            "x",
            -g.width / 2,
            g.width / 2,
            -g.total_end_wall,
            0.0,
            shape=eb_shape,
        )
        front_bak = cut_rect_opening(
            front_bak,
            (-g.door_width / 2, -g.total_end_wall - 0.1, 0.0),
            (g.door_width / 2, 0.1, g.door_height),
            eb_mat,
        )
        if not g.ports_in_door:
            for px, pzc in g.port_centres:
                front_bak = cut_rect_opening(
                    front_bak,
                    (px - g.port_width / 2, -g.total_end_wall - 0.1, pzc - g.port_height / 2),
                    (px + g.port_width / 2, 0.1, pzc + g.port_height / 2),
                    eb_mat,
                )
        parts += _trim_to_catenary(
            front_bak,
            profile(p_in, -g.total_end_wall, -g.end_wall),
            curve,
            "front-bak",
            "wall-backup",
        )
        back_bak = laid.wall_courses(
            "back-bak",
            end_courses,
            eb_mat,
            "x",
            -g.width / 2,
            g.width / 2,
            g.depth + g.end_wall,
            0.0,
            shape=eb_shape,
        )
        for ex in g.exit_centres:
            back_bak = cut_rect_opening(
                back_bak,
                (ex - g.exit_width / 2, g.depth - 0.1, 0.0),
                (ex + g.exit_width / 2, g.depth + g.total_end_wall + 0.1, g.exit_height),
                eb_mat,
            )
        parts += _trim_to_catenary(
            back_bak,
            profile(p_in, g.depth + g.end_wall, g.depth + g.total_end_wall),
            curve,
            "back-bak",
            "wall-backup",
        )

    # 4. Bricked front door flush with outer front wall
    door_mat = kiln.door.material.text()
    door_t = min(g.door_thickness, g.total_end_wall)
    door_shape = _wall_shape(door_t, g.brick_length, g.brick_width, g.brick_thickness)
    door_courses = max(1, math.ceil(g.door_height / g.brick_thickness))
    door_bricks = laid.wall_courses(
        "door",
        door_courses,
        door_mat,
        "x",
        -g.door_width / 2,
        g.door_width / 2,
        -g.total_end_wall,
        0.0,
        shape=door_shape,
    )
    if g.ports_in_door:
        for px, pzc in g.port_centres:
            door_bricks = cut_rect_opening(
                door_bricks,
                (px - g.port_width / 2, -g.total_end_wall - 0.1, pzc - g.port_height / 2),
                (px + g.port_width / 2, 0.1, pzc + g.port_height / 2),
                door_mat,
            )
    parts += _laid_parts(_cap_top(door_bricks, g.door_height), "door")

    # 5. Collection box & chimney behind back end wall
    parts += _chimney_parts(kiln, g)
    if kiln.plumbing is not None:
        z_hdr = max(0.20, g.port_z)
        x_pts = tuple(px for px, _ in g.port_centres) or (-0.15, 0.15)
        y_wall = -g.total_end_wall
        topo_s = kiln.plumbing.topology.text()
        topo: PlumbingTopology = (
            topo_s  # type: ignore[assignment]
            if topo_s in ("venturi", "power-burner", "forced-air-pipe", "oil-drip")
            else "venturi"
        )
        parts += plumbing_parts(
            header_start=(x_pts[0] - 0.15, y_wall - 0.18, z_hdr),
            header_axis="x",
            header_length=max(0.30, (x_pts[-1] - x_pts[0]) + 0.30),
            burner_anchors=tuple((px, y_wall, z_hdr) for px in x_pts),
            topology=topo,
        )
    return Solid(g, tuple(parts))
