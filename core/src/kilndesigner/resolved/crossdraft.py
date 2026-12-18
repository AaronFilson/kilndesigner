"""Brick-by-brick cross-draft kiln geometry and solid builder (Design 3 / schema: 3).

Supports both transverse sprung arches (``arch.spans == "across"``, e.g. PNW hybrid
cross-draft) and longitudinal sprung arches (``arch.spans == "along"``, e.g. Bowen Mountain,
Chappell Domura, Olsen 36 cu ft), single- or dual-wythe walls, optional depressed firebox pit
and bagwall, front or side bricked doors, rectangular burner inlet ports / flues, exit flues,
collection box, coursed chimney stack, damper slab, and optional corner steel bracing.

Coordinate frame:
- ``x`` across chamber width (``-width / 2`` left to ``+width / 2`` right)
- ``y`` along draft (``0`` inside front wall to ``depth`` inside back wall; chimney behind ``+y``)
- ``z`` vertical from ware floor (``0``; depressed firebox pit down to ``-firebox.pit_depth``)
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import build123d as bd

from kilndesigner.resolved import laid, steel
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.plumbing import PlumbingConfig, PlumbingTopology, plumbing_parts
from kilndesigner.resolved.solid import Curve, KilnPart, Solid, along_profile, box, less, profile
from kilndesigner.resolved.steel import (
    BarMember,
    FlatBar,
    Member,
    Steel,
    TieRod,
    angle,
    default_valve_spring,
    flat_bar,
    tie_rod_spec,
)

ARCH_VOUS_TARGET_M = 2.5 * laid.IN


def _wall_shape(
    thickness: float, brick_len: float, brick_wid: float, course_h: float
) -> laid.Shape:
    """Choose a brick shape whose laid width equals ``thickness`` cleanly without overlaps."""
    if abs(thickness - brick_len) < 1e-4:
        return laid.Shape(f"{thickness / laid.IN:g} in header", brick_wid, thickness, course_h)
    return laid.Shape(f"{thickness / laid.IN:g} in wall brick", brick_len, thickness, course_h)


def _laid_parts(bricks: Sequence[laid.Brick], kind: str) -> list[KilnPart]:
    return [KilnPart(p.name, kind, p.material, p.solid) for p in laid.parts(bricks)]


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class CrossdraftChamber(Strict):
    width: Value
    depth: Value
    height: Value  # ware floor to arch springing line
    wall: Value  # hot-face wythe thickness
    backup: Value  # outer backup wythe thickness (0 in for single-wythe)
    material: Value
    backup_material: Value | None = None


class CrossdraftArch(Strict):
    spans: Value  # "across" | "along"
    rise: Value
    thickness: Value  # total hot-face arch thickness
    rings: Value  # 1 or 2 concentric brick rings
    backup: Value  # insulating cover/blanket thickness over arch (may be 0 in)
    material: Value
    backup_material: Value | None = None


class CrossdraftFirebox(Strict):
    depth: Value  # front firebox / burner pit depth from front inner wall face
    pit_depth: Value  # drop below ware floor (0 in when level floor)
    bagwall_height: Value  # height above ware floor (0 in when omitted)
    bagwall_thickness: Value
    material: Value


class CrossdraftFloor(Strict):
    thickness: Value
    backup: Value
    material: Value
    backup_material: Value | None = None


class CrossdraftDoor(Strict):
    side: Value  # "front" | "left" | "right"
    width: Value
    height: Value
    thickness: Value
    material: Value
    from_front: Value | None = None  # center y from chamber front when door is on left/right


class CrossdraftPorts(Strict):
    burner_count: Value
    port_width: Value
    port_height: Value
    port_z: Value  # bottom of ports relative to ware floor (may be negative inside pit)
    in_door: Value  # 1 if burner ports penetrate bricked front door, 0 if fixed front wall
    material: Value | None = None
    salt_count: Value | None = None
    salt_diameter: Value | None = None
    spy_count: Value | None = None
    spy_diameter: Value | None = None


class CrossdraftExits(Strict):
    count: Value
    width: Value
    height: Value


class CrossdraftChimney(Strict):
    box_depth: Value  # inside front-to-back depth of flue collection box (0 in if direct)
    box_height: Value  # height of collection box top above ware floor
    width: Value  # inside flue width
    depth: Value  # inside flue front-to-back depth
    height: Value  # top above ware floor
    wall: Value
    material: Value
    damper_thickness: Value
    damper_material: Value


class CrossdraftFrame(Strict):
    corner: Value
    tie: Value
    tie_rod: Value | None = None
    spring: Value | None = None


class CrossdraftBurners(Strict):
    fuel: Value
    air_ratio: Value
    model: Value | None = None
    rating_each: Value | None = None
    firing_rate: Value | None = None


class CrossdraftSetting(Strict):
    width: Value
    depth: Value
    height: Value


class CrossdraftShell(Strict):
    brick_emissivity: Value


class CrossdraftPrinted(Strict):
    volume: Value | None = None
    outside_width: Value | None = None
    outside_depth: Value | None = None
    chimney_section: Value | None = None
    exit_area: Value | None = None
    gas_input: Value | None = None
    firing_hours: Value | None = None


class CrossdraftKiln(Resolved):
    kind: Literal["crossdraft"]
    brick: BrickModule
    chamber: CrossdraftChamber
    arch: CrossdraftArch
    firebox: CrossdraftFirebox
    floor: CrossdraftFloor
    door: CrossdraftDoor
    ports: CrossdraftPorts
    exits: CrossdraftExits
    chimney: CrossdraftChimney
    burners: CrossdraftBurners
    setting: CrossdraftSetting
    shell: CrossdraftShell
    load: Load
    site: Site
    rating: Rating
    frame: CrossdraftFrame | None = None
    plumbing: PlumbingConfig | None = None
    printed: CrossdraftPrinted = CrossdraftPrinted()


@dataclass(frozen=True)
class CrossdraftGeometry:
    """Validated dimensions (m) of one cross-draft kiln."""

    brick_length: float
    brick_width: float
    brick_thickness: float
    width: float
    depth: float
    height: float
    wall: float
    backup: float
    spans: Literal["across", "along"]
    rise: float
    arch_thickness: float
    arch_rings: int
    arch_backup: float
    pit_along: float
    pit_depth: float
    bagwall_height: float
    bagwall_thickness: float
    floor: float
    floor_backup: float
    door_side: Literal["front", "left", "right"]
    door_width: float
    door_height: float
    door_thickness: float
    door_from_front: float
    burner_count: int
    port_width: float
    port_height: float
    port_z: float
    ports_in_door: bool
    salt_count: int
    salt_diameter: float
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
    corner_angle: steel.Angle | None
    tie_angle: steel.Angle | None
    tie_rod_name: str | None = None
    spring_name: str | None = None

    @staticmethod
    def of(kiln: CrossdraftKiln) -> CrossdraftGeometry:
        b = kiln.brick
        bl, bw, bt = b.length.metres(), b.width.metres(), b.thickness.metres()
        if min(bl, bw, bt) <= 0:
            raise ValueError("brick module sizes must be positive")
        c, a, fb, fl = kiln.chamber, kiln.arch, kiln.firebox, kiln.floor
        width, depth, height = c.width.metres(), c.depth.metres(), c.height.metres()
        wall, backup = c.wall.metres(), c.backup.metres()
        if min(width, depth, height, wall) <= 0 or backup < 0:
            raise ValueError("chamber width, depth, height and wall must be positive")
        if backup > 0 and c.backup_material is None:
            raise ValueError("chamber.backup_material is required when chamber.backup > 0")
        spans_raw = a.spans.text().strip().lower()
        if spans_raw not in ("across", "along"):
            raise ValueError(f"arch.spans must be 'across' or 'along', got {spans_raw!r}")
        spans: Literal["across", "along"] = "across" if spans_raw == "across" else "along"
        arch_span = width if spans == "across" else depth
        rise = a.rise.metres()
        arch_t = a.thickness.metres()
        rings = a.rings.count()
        arch_bak = a.backup.metres()
        if rise <= 0 or rise > arch_span / 2 + 1e-6:
            raise ValueError(f"arch rise ({rise:.3f} m) must lie in (0, {arch_span / 2:.3f}] m")
        if arch_t <= 0 or rings not in (1, 2) or arch_bak < 0:
            raise ValueError("arch.thickness must be positive and arch.rings must be 1 or 2")
        if arch_bak > 0 and a.backup_material is None:
            raise ValueError("arch.backup_material is required when arch.backup > 0")
        pit_along = fb.depth.metres()
        pit_depth = fb.pit_depth.metres()
        bag_h = fb.bagwall_height.metres()
        bag_t = fb.bagwall_thickness.metres()
        if pit_along < 0 or pit_depth < 0 or bag_h < 0 or bag_t < 0:
            raise ValueError("firebox sizes cannot be negative")
        if pit_along + bag_t >= depth - 0.1:
            raise ValueError("firebox pit + bagwall leave no ware chamber length")
        if bag_h > 0 and bag_t <= 0:
            raise ValueError("bagwall_thickness must be positive when bagwall_height > 0")
        floor_t, floor_bak = fl.thickness.metres(), fl.backup.metres()
        if floor_t <= 0 or floor_bak < 0:
            raise ValueError("floor.thickness must be positive")
        if floor_bak > 0 and fl.backup_material is None:
            raise ValueError("floor.backup_material is required when floor.backup > 0")
        d = kiln.door
        dside_raw = d.side.text().strip().lower()
        if dside_raw not in ("front", "left", "right"):
            raise ValueError(f"door.side must be front, left, or right, got {dside_raw!r}")
        dside: Literal["front", "left", "right"] = (
            "front" if dside_raw == "front" else ("left" if dside_raw == "left" else "right")
        )
        dw, dh, dt = d.width.metres(), d.height.metres(), d.thickness.metres()
        if min(dw, dh, dt) <= 0:
            raise ValueError("door dimensions must be positive")
        from_front = depth / 2 if d.from_front is None else d.from_front.metres()
        face_span = width if dside == "front" else depth
        if dw >= face_span - 1e-4:
            raise ValueError("door is wider than its wall's inside face")
        if dside != "front":
            if from_front - dw / 2 <= 1e-4 or from_front + dw / 2 >= depth - 1e-4:
                raise ValueError("side door runs off the chamber ends")
            if spans == "along":
                curve = Curve(depth, height, rise)
                low_arch = min(
                    curve.inside(from_front - dw / 2 - depth / 2),
                    curve.inside(from_front + dw / 2 - depth / 2),
                )
                if dh > low_arch + 1e-6:
                    raise ValueError(
                        f"side door height ({dh:.3f} m) exceeds arch intrados ({low_arch:.3f} m)"
                    )
        elif dh > height + 1e-6:
            raise ValueError(f"front door height ({dh:.3f} m) exceeds springing ({height:.3f} m)")
        p = kiln.ports
        b_cnt = p.burner_count.count()
        pw, ph, pz = p.port_width.metres(), p.port_height.metres(), p.port_z.metres()
        in_door = bool(p.in_door.count())
        if b_cnt < 1 or min(pw, ph) <= 0:
            raise ValueError("ports need at least 1 burner and positive port size")
        if in_door and dside != "front":
            raise ValueError("ports.in_door=1 requires door.side='front'")
        if not in_door and dside == "front" and pz >= 0:
            raise ValueError("front burner ports cannot sit inside a front door unless in_door=1")
        if pz < -pit_depth - 1e-6:
            raise ValueError("burner port bottom sits below firebox pit floor")
        salt_cnt = 0 if p.salt_count is None else p.salt_count.count()
        salt_d = 0.0 if p.salt_diameter is None else p.salt_diameter.metres()
        spy_cnt = 0 if p.spy_count is None else p.spy_count.count()
        spy_d = 0.0 if p.spy_diameter is None else p.spy_diameter.metres()
        ex = kiln.exits
        ex_cnt, ex_w, ex_h = ex.count.count(), ex.width.metres(), ex.height.metres()
        if ex_cnt < 1 or min(ex_w, ex_h) <= 0:
            raise ValueError("exits must have count >= 1 and positive width/height")
        if ex_cnt * ex_w >= width - 1e-4:
            raise ValueError("exit flues don't fit across the back wall's inside width")
        if ex_h >= height - 1e-4:
            raise ValueError("exit flues reach above the back wall's springing height")
        ch = kiln.chimney
        bx_d, bx_h = ch.box_depth.metres(), ch.box_height.metres()
        ch_w, ch_d, ch_h, ch_wall = (
            ch.width.metres(),
            ch.depth.metres(),
            ch.height.metres(),
            ch.wall.metres(),
        )
        damper_t = ch.damper_thickness.metres()
        if bx_d < 0 or min(ch_w, ch_d, ch_h, ch_wall, damper_t) <= 0:
            raise ValueError("chimney dimensions must be positive")
        if bx_d > 0 and bx_h < ex_h:
            raise ValueError("collection box height must clear exit flues")
        s = kiln.setting
        sw, sd, sh = s.width.metres(), s.depth.metres(), s.height.metres()
        if min(sw, sd, sh) <= 0 or sw > width + 1e-6 or sd > depth - pit_along + 1e-6:
            raise ValueError("setting does not fit inside chamber ware space")
        c_ang = None if kiln.frame is None else angle(kiln.frame.corner.text())
        t_ang = None if kiln.frame is None else angle(kiln.frame.tie.text())
        rod_name = (
            "1/2-13"
            if kiln.frame is not None and kiln.frame.tie_rod is None
            else (
                None
                if kiln.frame is None or kiln.frame.tie_rod is None
                else kiln.frame.tie_rod.text()
            )
        )
        spr_name = (
            "Howards 98442"
            if kiln.frame is not None and kiln.frame.spring is None
            else (
                None
                if kiln.frame is None or kiln.frame.spring is None
                else kiln.frame.spring.text()
            )
        )
        return CrossdraftGeometry(
            brick_length=bl,
            brick_width=bw,
            brick_thickness=bt,
            width=width,
            depth=depth,
            height=height,
            wall=wall,
            backup=backup,
            spans=spans,
            rise=rise,
            arch_thickness=arch_t,
            arch_rings=rings,
            arch_backup=arch_bak,
            pit_along=pit_along,
            pit_depth=pit_depth,
            bagwall_height=bag_h,
            bagwall_thickness=bag_t,
            floor=floor_t,
            floor_backup=floor_bak,
            door_side=dside,
            door_width=dw,
            door_height=dh,
            door_thickness=dt,
            door_from_front=from_front,
            burner_count=b_cnt,
            port_width=pw,
            port_height=ph,
            port_z=pz,
            ports_in_door=in_door,
            salt_count=salt_cnt,
            salt_diameter=salt_d,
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
            damper_thickness=damper_t,
            setting_width=sw,
            setting_depth=sd,
            setting_height=sh,
            corner_angle=c_ang,
            tie_angle=t_ang,
            tie_rod_name=rod_name,
            spring_name=spr_name,
        )

    @property
    def total_wall(self) -> float:
        return self.wall + self.backup

    @property
    def arch_span(self) -> float:
        return self.width if self.spans == "across" else self.depth

    @property
    def arch_curve(self) -> Curve:
        return Curve(self.arch_span, self.height, self.rise)

    @property
    def crown(self) -> float:
        return self.height + self.rise

    @property
    def arch_total(self) -> float:
        return self.arch_thickness + self.arch_backup

    @property
    def top(self) -> float:
        return self.crown + self.arch_total

    @property
    def bottom(self) -> float:
        return -self.pit_depth - self.floor - self.floor_backup

    @property
    def outside_width(self) -> float:
        return self.width + 2 * self.total_wall

    @property
    def body_depth(self) -> float:
        return self.depth + 2 * self.total_wall

    @property
    def arch_section_area(self) -> float:
        return self.arch_curve.segment_area

    @property
    def chamber_volume(self) -> float:
        pit_vol = self.width * self.pit_along * self.pit_depth
        if self.spans == "across":
            return (self.width * self.height + self.arch_section_area) * self.depth + pit_vol
        return (self.depth * self.height + self.arch_section_area) * self.width + pit_vol

    @property
    def setting_volume(self) -> float:
        return self.setting_width * self.setting_depth * self.setting_height

    @property
    def port_centres(self) -> tuple[tuple[float, float], ...]:
        """(x, z_centre) of every burner port on the front wall/door face."""
        if self.ports_in_door:
            rows = max(1, (self.burner_count + 1) // 2)
            dx = min(self.door_width * 0.34, self.door_width / 2 - self.port_width)
            xs = (-dx, dx)
            pitch_z = max(self.port_height * 1.4, (self.door_height - 2 * self.port_height) / rows)
            out: list[tuple[float, float]] = []
            for r in range(rows):
                zc = self.port_z + self.port_height / 2 + r * pitch_z
                for x in xs:
                    if len(out) < self.burner_count:
                        out.append((x, zc))
            return tuple(out)
        # Paired along front firebox wall or single row evenly spaced across width
        if self.burner_count % 2 == 0 and self.burner_count >= 6 and self.pit_depth > 0:
            flues = self.burner_count // 2
            pitch = self.width / flues
            xs = [-self.width / 2 + (i + 0.5) * pitch for i in range(flues)]
            zc_lo = self.port_z + self.port_height * 0.28
            zc_hi = self.port_z + self.port_height * 0.72
            return tuple((x, zc) for x in xs for zc in (zc_lo, zc_hi))
        pitch = self.width / self.burner_count
        zc = self.port_z + self.port_height / 2
        return tuple((-self.width / 2 + (i + 0.5) * pitch, zc) for i in range(self.burner_count))

    @property
    def flue_groups(self) -> int:
        if (
            not self.ports_in_door
            and self.burner_count % 2 == 0
            and self.burner_count >= 6
            and self.pit_depth > 0
        ):
            return self.burner_count // 2
        return self.burner_count

    @property
    def port_area(self) -> float:
        return self.flue_groups * self.port_width * self.port_height

    @property
    def exit_centres(self) -> tuple[float, ...]:
        pitch = self.width / self.exits_count
        return tuple(-self.width / 2 + (i + 0.5) * pitch for i in range(self.exits_count))

    @property
    def exit_area(self) -> float:
        return self.exits_count * self.exit_width * self.exit_height

    @property
    def chimney_area(self) -> float:
        return self.chimney_width * self.chimney_depth

    @property
    def chimney_y0(self) -> float:
        return self.depth + self.total_wall + self.box_depth + self.chimney_wall

    @property
    def chimney_y1(self) -> float:
        return self.chimney_y0 + self.chimney_depth

    @property
    def damper_z(self) -> float:
        return max(self.box_height + 2 * self.brick_thickness, self.height * 0.75)

    @property
    def frame_steel(self) -> tuple[Steel, ...]:
        if self.corner_angle is None or self.tie_angle is None:
            return ()
        w2 = self.outside_width / 2
        y0, y1 = -self.total_wall, self.depth + self.total_wall
        z0 = -self.pit_depth
        z1 = self.height + self.rise + self.arch_total + self.tie_angle.leg
        h = z1 - z0
        body_y = y1 - y0
        out: list[Steel] = [
            Member("front left post", "corner", self.corner_angle, (-w2, y0, z0), "z", h, (-1, -1)),
            Member("front right post", "corner", self.corner_angle, (w2, y0, z0), "z", h, (1, -1)),
            Member("back left post", "corner", self.corner_angle, (-w2, y1, z0), "z", h, (-1, 1)),
            Member("back right post", "corner", self.corner_angle, (w2, y1, z0), "z", h, (1, 1)),
            Member(
                "front top tie",
                "top tie",
                self.tie_angle,
                (-w2, y0, z1),
                "x",
                self.outside_width,
                (-1, -1),
            ),
            Member(
                "back top tie",
                "top tie",
                self.tie_angle,
                (-w2, y1, z1),
                "x",
                self.outside_width,
                (1, -1),
            ),
            Member(
                "left top tie",
                "top tie",
                self.tie_angle,
                (-w2, y0, z1),
                "y",
                body_y,
                (-1, -1),
            ),
            Member(
                "right top tie",
                "top tie",
                self.tie_angle,
                (w2, y0, z1),
                "y",
                body_y,
                (1, -1),
            ),
            Member(
                "left bottom tie",
                "bottom tie",
                self.tie_angle,
                (-w2, y0, z0),
                "y",
                body_y,
                (-1, 1),
            ),
            Member(
                "right bottom tie",
                "bottom tie",
                self.tie_angle,
                (w2, y0, z0),
                "y",
                body_y,
                (1, 1),
            ),
        ]
        if self.spans == "across":
            out.extend(
                (
                    Member(
                        "left skewback brace",
                        "skewback brace",
                        self.tie_angle,
                        (-w2, y0, self.height),
                        "y",
                        body_y,
                        (-1, 1),
                    ),
                    Member(
                        "right skewback brace",
                        "skewback brace",
                        self.tie_angle,
                        (w2, y0, self.height),
                        "y",
                        body_y,
                        (1, 1),
                    ),
                )
            )
        else:
            out.append(
                Member(
                    "front skewback brace",
                    "skewback brace",
                    self.tie_angle,
                    (-w2, y0, self.height),
                    "x",
                    self.outside_width,
                    (-1, 1),
                )
            )
            if self.box_depth <= laid.HAIR or self.height > self.box_height + self.brick_thickness:
                out.append(
                    Member(
                        "back skewback brace",
                        "skewback brace",
                        self.tie_angle,
                        (-w2, y1, self.height),
                        "x",
                        self.outside_width,
                        (1, 1),
                    )
                )
        if self.tie_rod_name is not None:
            rod_spec = tie_rod_spec(self.tie_rod_name)
            spring = (
                default_valve_spring(self.spring_name)
                if self.spring_name is not None and self.spring_name != "none"
                else None
            )
            overhang = spring.free_length + 0.020 if spring is not None else 0.035
            rod_r = rod_spec.diameter / 2
            z_rod = z1 + (spring.outer_diameter / 2 if spring is not None else rod_r)
            saddle_h = z_rod - rod_r - z1
            if self.spans == "across":
                rod_len = self.outside_width + 2 * overhang
                for idx, yr in enumerate((self.depth / 3.0, 2.0 * self.depth / 3.0), start=1):
                    out.append(
                        TieRod(
                            f"arch tie rod {idx}",
                            "tie rod",
                            rod_spec,
                            (-w2 - overhang, yr, z_rod),
                            "x",
                            rod_len,
                            spring=spring,
                        )
                    )
                    if saddle_h > 1e-4:
                        for side_n, sx in (("left", -w2 - self.tie_angle.thickness), ("right", w2)):
                            s_bar = flat_bar("1/4x2")
                            out.append(
                                BarMember(
                                    f"tie rod {idx} {side_n} saddle",
                                    "tie rod",
                                    FlatBar(
                                        "saddle",
                                        saddle_h,
                                        s_bar.width,
                                        s_bar.weight,
                                        saddle_h * s_bar.width,
                                        s_bar.sx_strong,
                                        s_bar.sx_weak,
                                    ),
                                    (sx, yr - s_bar.width / 2, z1),
                                    "x",
                                    self.tie_angle.thickness,
                                    "z",
                                )
                            )
            else:
                chimney_out_x = self.chimney_width / 2 + self.chimney_wall
                rod_x = min(w2 - 0.08, max(chimney_out_x + 0.08, w2 * 0.65))
                rod_len = body_y + 2 * overhang
                for idx, xr in enumerate((-rod_x, rod_x), start=1):
                    out.append(
                        TieRod(
                            f"arch tie rod {idx}",
                            "tie rod",
                            rod_spec,
                            (xr, y0 - overhang, z_rod),
                            "y",
                            rod_len,
                            spring=spring,
                        )
                    )
                    if saddle_h > 1e-4:
                        for end_n, sy in (("front", y0 - self.tie_angle.thickness), ("back", y1)):
                            s_bar = flat_bar("1/4x2")
                            out.append(
                                BarMember(
                                    f"tie rod {idx} {end_n} saddle",
                                    "tie rod",
                                    FlatBar(
                                        "saddle",
                                        saddle_h,
                                        s_bar.width,
                                        s_bar.weight,
                                        saddle_h * s_bar.width,
                                        s_bar.sx_strong,
                                        s_bar.sx_weak,
                                    ),
                                    (xr - s_bar.width / 2, sy, z1),
                                    "y",
                                    self.tie_angle.thickness,
                                    "z",
                                )
                            )
        # Chimney damper guide rails along the projecting damper slot
        bar = flat_bar("1/4x1")
        cw2 = self.chimney_width / 2
        reach = cw2 + self.chimney_wall / 2
        cy_b = self.chimney_y1 + self.chimney_wall
        guide_len = self.chimney_depth + self.chimney_wall
        dz0 = self.damper_z
        out.extend(
            (
                BarMember(
                    "damper guide left",
                    "damper guide",
                    bar,
                    (-reach - bar.thickness, cy_b, dz0),
                    "y",
                    guide_len,
                    "x",
                ),
                BarMember(
                    "damper guide right",
                    "damper guide",
                    bar,
                    (reach, cy_b, dz0),
                    "y",
                    guide_len,
                    "x",
                ),
            )
        )
        return tuple(out)


CrossdraftSolid = Solid[CrossdraftGeometry]


def _arch_steps(g: CrossdraftGeometry) -> int:
    c = g.arch_curve
    ro = c.radius + g.arch_thickness
    n = max(7, math.ceil(2 * c.half_angle * ro / ARCH_VOUS_TARGET_M))
    return n if n % 2 == 1 else n + 1


def _gable_mask(g: CrossdraftGeometry, start: float, end: float) -> bd.Part:
    """Solid volume under the arch intrados above z = 0, matching ring-1 voussoir facets."""
    c = g.arch_curve
    half = c.half_angle
    steps = _arch_steps(g)
    if g.spans == "across":
        pts = [(-g.width / 2, 0.0), (g.width / 2, 0.0)]
        for i in range(steps + 1):
            theta = half - 2 * half * i / steps
            pts.append((c.radius * math.sin(theta), c.centre + c.radius * math.cos(theta)))
        return profile(pts, start, end)
    # spans == "along": arch curve in (y, z), extruded along x
    y_mid = g.depth / 2
    pts = [(0.0, 0.0), (g.depth, 0.0)]
    for i in range(steps + 1):
        theta = half - 2 * half * i / steps
        pts.append((y_mid + c.radius * math.sin(theta), c.centre + c.radius * math.cos(theta)))
    return along_profile(pts, start, end)


def _cap_top(bricks: list[laid.Brick], max_z: float) -> list[laid.Brick]:
    """Clip bricks cleanly at ``max_z`` so bearing walls never penetrate skewbacks or arch."""
    out: list[laid.Brick] = []
    for b in bricks:
        if b.low[2] >= max_z - laid.HAIR:
            continue
        if b.high[2] > max_z + laid.HAIR:
            out.append(
                laid.Brick(
                    b.part,
                    b.course,
                    b.material,
                    b.shape,
                    b.low,
                    (b.high[0], b.high[1], max_z),
                    cut=True,
                )
            )
        else:
            out.append(b)
    return out


def cut_rect_opening(
    bricks: list[laid.Brick],
    low: laid.Point,
    high: laid.Point,
    axis: laid.Axis,
    material: str,
) -> list[laid.Brick]:
    """Cut a rectangular opening along ``axis``, restoring partial-course lintels/sills."""
    out = laid.without(bricks, low, high, axis)
    i = 0 if axis == "x" else 1
    for b in bricks:
        clear = any(
            b.high[k] <= low[k] + laid.HAIR or b.low[k] >= high[k] - laid.HAIR for k in range(3)
        )
        if clear or b.outline is not None:
            continue
        seg0, seg1 = max(b.low[i], low[i]), min(b.high[i], high[i])
        if seg1 - seg0 <= laid.HAIR:
            continue
        if b.low[2] < low[2] - laid.HAIR:
            bot_lo = (seg0, b.low[1], b.low[2]) if axis == "x" else (b.low[0], seg0, b.low[2])
            bot_hi = (seg1, b.high[1], low[2]) if axis == "x" else (b.high[0], seg1, low[2])
            out.append(laid.Brick(b.part, b.course, material, b.shape, bot_lo, bot_hi, cut=True))
        if b.high[2] > high[2] + laid.HAIR:
            top_lo = (seg0, b.low[1], high[2]) if axis == "x" else (b.low[0], seg0, high[2])
            top_hi = (seg1, b.high[1], b.high[2]) if axis == "x" else (b.high[0], seg1, b.high[2])
            out.append(laid.Brick(b.part, b.course, material, b.shape, top_lo, top_hi, cut=True))
    return out


def _trim_gable(
    bricks: list[laid.Brick],
    mask: bd.Part,
    springing: float,
    part_prefix: str,
    kind: str,
) -> list[KilnPart]:
    """Keep bricks intact below ``springing``; trim only gable bricks against ``mask``."""
    out: list[KilnPart] = []
    trimmed_idx = 0
    plain: list[laid.Brick] = []
    for b in bricks:
        if b.high[2] <= springing + laid.HAIR:
            plain.append(b)
            continue
        raw = box(b.low, b.high)
        piece = raw & mask
        if isinstance(piece, bd.Part) and piece.volume > 10.0:
            trimmed_idx += 1
            out.append(KilnPart(f"{part_prefix} gable {trimmed_idx}", kind, b.material, piece))
    return _laid_parts(plain, kind) + out


def _floor_parts(kiln: CrossdraftKiln, g: CrossdraftGeometry) -> list[KilnPart]:
    """Coursed floor slabs (and pit floor + step wall when firebox.pit_depth > 0)."""
    fl_mat = kiln.floor.material.text()
    half_x = g.width / 2 + g.total_wall
    parts: list[KilnPart] = []
    ware_y0 = g.pit_along if g.pit_depth > laid.HAIR else -g.total_wall
    ware_y1 = g.depth + g.total_wall
    parts.append(
        KilnPart(
            "ware floor",
            "floor",
            fl_mat,
            box((-half_x, ware_y0, -g.floor), (half_x, ware_y1, 0.0)),
        )
    )
    if g.floor_backup > laid.HAIR:
        assert kiln.floor.backup_material is not None
        bak_mat = kiln.floor.backup_material.text()
        parts.append(
            KilnPart(
                "ware floor backup",
                "floor-backup",
                bak_mat,
                box((-half_x, ware_y0, -g.floor - g.floor_backup), (half_x, ware_y1, -g.floor)),
            )
        )
    if g.pit_depth > laid.HAIR:
        parts.append(
            KilnPart(
                "firebox pit floor",
                "floor",
                fl_mat,
                box(
                    (-half_x, -g.total_wall, -g.pit_depth - g.floor),
                    (half_x, g.pit_along, -g.pit_depth),
                ),
            )
        )
        if g.floor_backup > laid.HAIR:
            assert kiln.floor.backup_material is not None
            parts.append(
                KilnPart(
                    "firebox pit backup",
                    "floor-backup",
                    kiln.floor.backup_material.text(),
                    box(
                        (-half_x, -g.total_wall, -g.pit_depth - g.floor - g.floor_backup),
                        (half_x, g.pit_along, -g.pit_depth - g.floor),
                    ),
                )
            )
        # Retaining pit step under front edge of ware floor when pit is deeper than ware floor slab
        step_top = -g.floor - g.floor_backup
        step_bot = -g.pit_depth
        if step_top - step_bot > laid.HAIR:
            step_w = min(g.brick_width, ware_y1 - ware_y0)
            parts.append(
                KilnPart(
                    "pit step wall",
                    "floor",
                    fl_mat,
                    box((-half_x, ware_y0, step_bot), (half_x, ware_y0 + step_w, step_top)),
                )
            )
        # Side pit cheeks closing [-pit_depth, 0] beside pit without overlapping front backup
        for side_name, sx0, sx1 in (
            ("left pit cheek", -g.width / 2 - g.wall, -g.width / 2),
            ("right pit cheek", g.width / 2, g.width / 2 + g.wall),
        ):
            parts.append(
                KilnPart(
                    side_name,
                    "wall",
                    kiln.chamber.material.text(),
                    box((sx0, -g.wall, -g.pit_depth), (sx1, g.pit_along, 0.0)),
                )
            )
        if g.backup > laid.HAIR and kiln.chamber.backup_material is not None:
            bak_mat = kiln.chamber.backup_material.text()
            for side_name, sx0, sx1 in (
                ("left pit backup", -g.width / 2 - g.total_wall, -g.width / 2 - g.wall),
                ("right pit backup", g.width / 2 + g.wall, g.width / 2 + g.total_wall),
            ):
                parts.append(
                    KilnPart(
                        side_name,
                        "wall-backup",
                        bak_mat,
                        box((sx0, -g.total_wall, -g.pit_depth), (sx1, g.pit_along, 0.0)),
                    )
                )
    return parts


def _cut_ports(bricks: list[laid.Brick], g: CrossdraftGeometry, mat: str) -> list[laid.Brick]:
    """Remove rectangular burner port openings on the front wall or front door."""
    out = bricks
    for x, zc in g.port_centres:
        z0 = zc - g.port_height / 2
        out = cut_rect_opening(
            out,
            (x - g.port_width / 2, -g.total_wall - 0.1, z0),
            (x + g.port_width / 2, 0.1, z0 + g.port_height),
            "x",
            mat,
        )
    return out


def _arch_parts(kiln: CrossdraftKiln, g: CrossdraftGeometry) -> list[KilnPart]:
    """Radial wedge voussoirs + skewbacks + optional arch backup."""
    c = g.arch_curve
    half = c.half_angle
    ext0, ext1 = (
        (-g.total_wall, g.depth + g.total_wall)
        if g.spans == "across"
        else (-g.width / 2 - g.total_wall, g.width / 2 + g.total_wall)
    )
    arch_mat = kiln.arch.material.text()
    ring_t = g.arch_thickness / g.arch_rings
    parts: list[KilnPart] = []

    def _extrude_xz(pts: list[tuple[float, float]]) -> bd.Part:
        if g.spans == "across":
            return profile(pts, ext0, ext1)
        return along_profile(pts, ext0, ext1)

    mid_shift = 0.0 if g.spans == "across" else g.depth / 2
    n_vous = _arch_steps(g)
    dtheta = 2 * half / n_vous
    for r_idx in range(g.arch_rings):
        ri = c.radius + r_idx * ring_t
        ro = ri + ring_t
        for i in range(n_vous):
            t0 = -half + i * dtheta
            t1 = -half + (i + 1) * dtheta
            pts = [
                (mid_shift + ri * math.sin(t0), c.centre + ri * math.cos(t0)),
                (mid_shift + ri * math.sin(t1), c.centre + ri * math.cos(t1)),
                (mid_shift + ro * math.sin(t1), c.centre + ro * math.cos(t1)),
                (mid_shift + ro * math.sin(t0), c.centre + ro * math.cos(t0)),
            ]
            parts.append(
                KilnPart(f"arch ring{r_idx + 1} v{i + 1}", "arch", arch_mat, _extrude_xz(pts))
            )

    # Skewbacks sitting on the bearing walls between radial ends and outer wall faces
    r_tot = c.radius + g.arch_thickness
    span_half = g.arch_span / 2
    x_out_off = r_tot * math.sin(half)
    z_out = c.centre + r_tot * math.cos(half)
    outer_edge = span_half + g.wall
    if outer_edge > x_out_off + laid.HAIR:
        for side, name in ((-1, "skewback left"), (1, "skewback right")):
            if g.spans == "across":
                pts = [
                    (side * span_half, g.height),
                    (side * x_out_off, z_out),
                    (side * outer_edge, z_out),
                    (side * outer_edge, g.height),
                ]
            else:
                pts = [
                    (mid_shift + side * span_half, g.height),
                    (mid_shift + side * x_out_off, z_out),
                    (mid_shift + side * outer_edge, z_out),
                    (mid_shift + side * outer_edge, g.height),
                ]
            parts.append(KilnPart(name, "skewback", arch_mat, _extrude_xz(pts)))

    if g.arch_backup > laid.HAIR:
        assert kiln.arch.backup_material is not None
        bak_mat = kiln.arch.backup_material.text()
        rb0 = c.radius + g.arch_thickness
        rb1 = rb0 + g.arch_backup
        for i in range(n_vous):
            t0 = -half + i * dtheta
            t1 = -half + (i + 1) * dtheta
            pts = [
                (mid_shift + rb0 * math.sin(t0), c.centre + rb0 * math.cos(t0)),
                (mid_shift + rb0 * math.sin(t1), c.centre + rb0 * math.cos(t1)),
                (mid_shift + rb1 * math.sin(t1), c.centre + rb1 * math.cos(t1)),
                (mid_shift + rb1 * math.sin(t0), c.centre + rb1 * math.cos(t0)),
            ]
            parts.append(KilnPart(f"arch backup {i + 1}", "arch-backup", bak_mat, _extrude_xz(pts)))
    return parts


def _chimney_parts(kiln: CrossdraftKiln, g: CrossdraftGeometry) -> list[KilnPart]:
    """Collection box behind back wall + coursed chimney shaft + damper slab."""
    parts: list[KilnPart] = []
    ch_mat = kiln.chimney.material.text()
    dm_mat = kiln.chimney.damper_material.text()
    y_back = g.depth + g.total_wall
    if g.box_depth > laid.HAIR:
        hw_in = g.width / 2
        hw_out = hw_in + g.total_wall
        y_box_in = y_back + g.box_depth
        y_box_out = y_box_in + g.chimney_wall
        # Collection box floor, side walls, back wall under chimney, and top cap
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
        # Cap slab with borehole over the chimney shaft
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

    # Chimney shaft above collection box (or from ware floor behind back wall)
    cw2 = g.chimney_width / 2
    cw_out = cw2 + g.chimney_wall
    cy0, cy1 = g.chimney_y0, g.chimney_y1
    cy_f = cy0 - g.chimney_wall
    cy_b = cy1 + g.chimney_wall
    shaft = less(
        box((-cw_out, cy_f, shaft_z0), (cw_out, cy_b, g.chimney_height)),
        box((-cw2, cy0, shaft_z0 - 0.01), (cw2, cy1, g.chimney_height + 0.01)),
    )
    dz0 = g.damper_z
    dz1 = dz0 + g.damper_thickness
    slot = box(
        (-cw2 - g.chimney_wall / 2, cy0 - 0.01, dz0), (cw2 + g.chimney_wall / 2, cy_b + 0.01, dz1)
    )
    shaft = less(shaft, slot)
    parts.append(KilnPart("chimney stack", "chimney", ch_mat, shaft))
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


def build(kiln: CrossdraftKiln) -> CrossdraftSolid:
    """Build the full brick-by-brick cross-draft solid."""
    g = CrossdraftGeometry.of(kiln)
    c_mat = kiln.chamber.material.text()
    bak_mat = None if kiln.chamber.backup_material is None else kiln.chamber.backup_material.text()
    hot_shape = _wall_shape(g.wall, g.brick_length, g.brick_width, g.brick_thickness)

    side_top = g.crown if g.spans == "along" else g.height
    end_top = g.crown if g.spans == "across" else g.height
    side_courses = max(1, round(side_top / g.brick_thickness))
    end_courses = max(1, round(end_top / g.brick_thickness))
    # Ensure walls reach >= springing height cleanly without leaving gap under arch
    if side_courses * g.brick_thickness < side_top - laid.HAIR:
        side_courses += 1
    if end_courses * g.brick_thickness < end_top - laid.HAIR:
        end_courses += 1

    parts: list[KilnPart] = _floor_parts(kiln, g)

    # 1. Left & right hot-face walls along y in [-wall, depth + wall]
    left_hot = laid.wall_courses(
        "left-wall",
        side_courses,
        c_mat,
        "y",
        -g.wall,
        g.depth + g.wall,
        -g.width / 2 - g.wall,
        0.0,
        shape=hot_shape,
    )
    right_hot = laid.wall_courses(
        "right-wall",
        side_courses,
        c_mat,
        "y",
        -g.wall,
        g.depth + g.wall,
        g.width / 2,
        0.0,
        shape=hot_shape,
    )
    door_y0, door_y1 = g.door_from_front - g.door_width / 2, g.door_from_front + g.door_width / 2
    if g.door_side == "left":
        left_hot = cut_rect_opening(
            left_hot,
            (-g.width / 2 - g.total_wall - 0.1, door_y0, 0.0),
            (0.0, door_y1, g.door_height),
            "y",
            c_mat,
        )
    elif g.door_side == "right":
        right_hot = cut_rect_opening(
            right_hot,
            (0.0, door_y0, 0.0),
            (g.width / 2 + g.total_wall + 0.1, door_y1, g.door_height),
            "y",
            c_mat,
        )

    if g.spans == "along":
        mask_l = _gable_mask(g, -g.width / 2 - g.wall, -g.width / 2)
        mask_r = _gable_mask(g, g.width / 2, g.width / 2 + g.wall)
        parts += _trim_gable(left_hot, mask_l, g.height, "left", "wall")
        parts += _trim_gable(right_hot, mask_r, g.height, "right", "wall")
    else:
        parts += _laid_parts(_cap_top(left_hot, g.height), "wall")
        parts += _laid_parts(_cap_top(right_hot, g.height), "wall")

    # 2. Front & back hot-face walls across x in [-width/2, width/2]
    front_z0 = -g.pit_depth if g.pit_depth > laid.HAIR else 0.0
    front_courses = end_courses + (
        round(g.pit_depth / g.brick_thickness) if g.pit_depth > laid.HAIR else 0
    )
    front_hot = laid.wall_courses(
        "front-wall",
        front_courses,
        c_mat,
        "x",
        -g.width / 2,
        g.width / 2,
        -g.wall,
        front_z0,
        shape=hot_shape,
    )
    if g.door_side == "front":
        front_hot = cut_rect_opening(
            front_hot,
            (-g.door_width / 2, -g.total_wall - 0.1, 0.0),
            (g.door_width / 2, 0.1, g.door_height),
            "x",
            c_mat,
        )
    if not g.ports_in_door:
        front_hot = _cut_ports(front_hot, g, c_mat)

    back_hot = laid.wall_courses(
        "back-wall",
        end_courses,
        c_mat,
        "x",
        -g.width / 2,
        g.width / 2,
        g.depth,
        0.0,
        shape=hot_shape,
    )
    for ex_x in g.exit_centres:
        back_hot = cut_rect_opening(
            back_hot,
            (ex_x - g.exit_width / 2, g.depth - 0.1, 0.0),
            (ex_x + g.exit_width / 2, g.depth + g.total_wall + 0.1, g.exit_height),
            "x",
            c_mat,
        )
    if g.spans == "across":
        parts += _trim_gable(front_hot, _gable_mask(g, -g.wall, 0.0), g.height, "front", "wall")
        parts += _trim_gable(
            back_hot, _gable_mask(g, g.depth, g.depth + g.wall), g.height, "back", "wall"
        )
    else:
        parts += _laid_parts(_cap_top(front_hot, g.height), "wall")
        parts += _laid_parts(_cap_top(back_hot, g.height), "wall")

    # 3. Backup wythe walls when chamber.backup > 0
    if g.backup > laid.HAIR and bak_mat is not None:
        bak_shape = _wall_shape(g.backup, g.brick_length, g.brick_width, g.brick_thickness)
        left_bak = laid.wall_courses(
            "left-bak",
            side_courses,
            bak_mat,
            "y",
            -g.total_wall,
            g.depth + g.total_wall,
            -g.width / 2 - g.total_wall,
            0.0,
            shape=bak_shape,
        )
        right_bak = laid.wall_courses(
            "right-bak",
            side_courses,
            bak_mat,
            "y",
            -g.total_wall,
            g.depth + g.total_wall,
            g.width / 2 + g.wall,
            0.0,
            shape=bak_shape,
        )
        if g.door_side == "left":
            left_bak = cut_rect_opening(
                left_bak,
                (-g.width / 2 - g.total_wall - 0.1, door_y0, 0.0),
                (0.0, door_y1, g.door_height),
                "y",
                bak_mat,
            )
        elif g.door_side == "right":
            right_bak = cut_rect_opening(
                right_bak,
                (0.0, door_y0, 0.0),
                (g.width / 2 + g.total_wall + 0.1, door_y1, g.door_height),
                "y",
                bak_mat,
            )
        front_bak = laid.wall_courses(
            "front-bak",
            front_courses,
            bak_mat,
            "x",
            -g.width / 2 - g.wall,
            g.width / 2 + g.wall,
            -g.total_wall,
            front_z0,
            shape=bak_shape,
        )
        if g.door_side == "front":
            front_bak = cut_rect_opening(
                front_bak,
                (-g.door_width / 2, -g.total_wall - 0.1, 0.0),
                (g.door_width / 2, 0.1, g.door_height),
                "x",
                bak_mat,
            )
        if not g.ports_in_door:
            front_bak = _cut_ports(front_bak, g, bak_mat)
        back_bak = laid.wall_courses(
            "back-bak",
            end_courses,
            bak_mat,
            "x",
            -g.width / 2 - g.wall,
            g.width / 2 + g.wall,
            g.depth + g.wall,
            0.0,
            shape=bak_shape,
        )
        for ex_x in g.exit_centres:
            back_bak = cut_rect_opening(
                back_bak,
                (ex_x - g.exit_width / 2, g.depth - 0.1, 0.0),
                (ex_x + g.exit_width / 2, g.depth + g.total_wall + 0.1, g.exit_height),
                "x",
                bak_mat,
            )
        if g.spans == "across":
            parts += _laid_parts(_cap_top(left_bak, g.height), "wall-backup")
            parts += _laid_parts(_cap_top(right_bak, g.height), "wall-backup")
            parts += _trim_gable(
                front_bak,
                _gable_mask(g, -g.total_wall, -g.wall),
                g.height,
                "front-bak",
                "wall-backup",
            )
            parts += _trim_gable(
                back_bak,
                _gable_mask(g, g.depth + g.wall, g.depth + g.total_wall),
                g.height,
                "back-bak",
                "wall-backup",
            )
        else:
            parts += _trim_gable(
                left_bak,
                _gable_mask(g, -g.width / 2 - g.total_wall, -g.width / 2 - g.wall),
                g.height,
                "left-bak",
                "wall-backup",
            )
            parts += _trim_gable(
                right_bak,
                _gable_mask(g, g.width / 2 + g.wall, g.width / 2 + g.total_wall),
                g.height,
                "right-bak",
                "wall-backup",
            )
            parts += _laid_parts(_cap_top(front_bak, g.height), "wall-backup")
            parts += _laid_parts(_cap_top(back_bak, g.height), "wall-backup")

    # 4. Bricked door filling opening cleanly (flush on outer face so enclosure is watertight)
    door_mat = kiln.door.material.text()
    door_shape = _wall_shape(
        min(g.door_thickness, g.total_wall), g.brick_length, g.brick_width, g.brick_thickness
    )
    door_courses = max(1, round(g.door_height / g.brick_thickness))
    if door_courses * g.brick_thickness < g.door_height - laid.HAIR:
        door_courses += 1
    if g.door_side == "front":
        dy = -g.total_wall if g.door_thickness <= g.total_wall else -g.door_thickness
        door_bricks = laid.wall_courses(
            "door",
            door_courses,
            door_mat,
            "x",
            -g.door_width / 2,
            g.door_width / 2,
            dy,
            0.0,
            shape=door_shape,
        )
        if g.ports_in_door:
            door_bricks = _cut_ports(door_bricks, g, door_mat)
    elif g.door_side == "left":
        dx = -g.width / 2 - g.total_wall
        door_bricks = laid.wall_courses(
            "door", door_courses, door_mat, "y", door_y0, door_y1, dx, 0.0, shape=door_shape
        )
    else:
        dx = g.width / 2 + g.total_wall - min(g.door_thickness, g.total_wall)
        door_bricks = laid.wall_courses(
            "door", door_courses, door_mat, "y", door_y0, door_y1, dx, 0.0, shape=door_shape
        )
    # Clip top of door bricks cleanly at door_height so they never protrude into arch
    door_bricks = _cap_top(door_bricks, g.door_height)
    parts += _laid_parts(door_bricks, "door")

    # 5. Optional bagwall behind firebox pit
    if g.bagwall_height > laid.HAIR and g.bagwall_thickness > laid.HAIR:
        bag_shape = _wall_shape(
            g.bagwall_thickness, g.brick_length, g.brick_width, g.brick_thickness
        )
        bag_courses = max(1, round(g.bagwall_height / g.brick_thickness))
        bag_bricks = laid.wall_courses(
            "bag-wall",
            bag_courses,
            kiln.firebox.material.text(),
            "x",
            -g.width / 2,
            g.width / 2,
            g.pit_along,
            0.0,
            shape=bag_shape,
        )
        parts += _laid_parts(bag_bricks, "bag-wall")

    # 6. Sprung arch + skewbacks + backup, then chimney + optional steel frame
    parts += _arch_parts(kiln, g)
    parts += _chimney_parts(kiln, g)
    for m in g.frame_steel:
        parts.append(KilnPart(m.name, "steel", "A36 steel", m.solid))
    if kiln.plumbing is not None:
        x_hdr = -g.outside_width / 2 - 0.18
        z_hdr = max(0.22, g.height * 0.25)
        y_pts = (0.20 * g.depth, 0.80 * g.depth)
        topo_s = kiln.plumbing.topology.text()
        topo: PlumbingTopology = (
            topo_s  # type: ignore[assignment]
            if topo_s in ("venturi", "power-burner", "forced-air-pipe", "oil-drip")
            else "venturi"
        )
        parts += plumbing_parts(
            header_start=(x_hdr, y_pts[0], z_hdr),
            header_axis="y",
            header_length=max(0.25, y_pts[-1] - y_pts[0]),
            burner_anchors=tuple((-g.outside_width / 2, y, z_hdr) for y in y_pts),
            topology=topo,
        )
    return Solid(g, tuple(parts))
