"""Brick-by-brick box and car electric kiln geometry and solid builder (Design 3 / schema: 3).

Models front-loading IFB electric kilns (e.g., ``example-electric-front-loader``) and heavy
car/trolley electric kilns (Olsen pp.244-245 ``electric-car-45``) with brick-by-brick walls,
optional blanket/IFB backup, flat roof lid, front bricked/plug door, optional spy/peep holes,
and AISC equal-leg angle-iron perimeter frame (Olsen p.248).

Coordinate frame:
- ``x`` across inside chamber width (``-width / 2`` left to ``+width / 2`` right)
- ``y`` front-to-back depth (``0`` inside door face to ``depth`` inside back wall)
- ``z`` vertical from ware/car deck top (``0`` to inside roof underside ``height``)
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from kilndesigner.resolved import doors, laid, steel
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.solid import KilnPart, Solid, box, cylinder_at, less
from kilndesigner.resolved.steel import IN, Member, angle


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
    wall: Value
    backup: Value
    material: Value
    backup_material: Value | None = None
    car: Value | None = None


class Roof(Strict):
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
    thickness: Value
    backup: Value
    material: Value
    backup_material: Value | None = None
    width: Value | None = None
    height: Value | None = None
    hinged: Value | None = None
    gasket: Value | None = None


class BoxElements(Strict):
    power: Value
    voltage: Value
    phase: Value
    count: Value
    in_series: Value
    alloy: Value
    wire_gauge: Value
    coil_ratio: Value
    heated_walls: list[Value]


class Peeps(Strict):
    count: Value
    diameter: Value


class Frame(Strict):
    angle: Value


class Shell(Strict):
    steel_emissivity: Value


class Printed(Strict):
    volume: Value | None = None
    outside_width: Value | None = None
    outside_depth: Value | None = None
    power: Value | None = None
    breaker: Value | None = None
    firing_hours: Value | None = None


class BoxElectricKiln(Resolved):
    kind: Literal["box-electric"]
    brick: BrickModule
    chamber: Chamber
    roof: Roof
    floor: Floor
    door: Door
    elements: BoxElements
    frame: Frame
    shell: Shell
    load: Load
    site: Site
    rating: Rating
    peeps: Peeps | None = None
    printed: Printed = Printed()


VALID_WALLS = frozenset({"left", "right", "back", "front"})


@dataclass(frozen=True)
class BoxElectricGeometry:
    brick_length: float
    brick_width: float
    brick_thickness: float
    width: float
    depth: float
    height: float
    wall: float
    backup: float
    car: bool
    roof_thickness: float
    roof_backup: float
    floor: float
    floor_backup: float
    door_width: float
    door_height: float
    door_thickness: float
    door_backup: float
    power: float
    voltage: float
    phase: int
    coil_count: int
    in_series: int
    alloy: str
    wire_gauge: int
    coil_ratio: float
    heated_walls: tuple[str, ...]
    peeps_count: int
    peep_diameter: float
    frame_angle: steel.Angle
    door_hinged: bool = False
    door_gasket: float = 0.0

    @staticmethod
    def of(kiln: BoxElectricKiln) -> BoxElectricGeometry:
        b = kiln.brick
        bl, bw, bt = b.length.metres(), b.width.metres(), b.thickness.metres()
        if min(bl, bw, bt) <= 0:
            raise ValueError("brick module sizes must be positive")
        c, r, fl, d = kiln.chamber, kiln.roof, kiln.floor, kiln.door
        width, depth, height = c.width.metres(), c.depth.metres(), c.height.metres()
        wall, backup = c.wall.metres(), c.backup.metres()
        if min(width, depth, height, wall) <= 0 or backup < 0:
            raise ValueError("chamber sizes must be positive")
        if backup > 0 and c.backup_material is None:
            raise ValueError("chamber.backup_material is required when chamber.backup > 0")
        car = False if c.car is None else bool(c.car.count())
        roof_t, roof_bak = r.thickness.metres(), r.backup.metres()
        if roof_t <= 0 or roof_bak < 0:
            raise ValueError("roof.thickness must be positive")
        if roof_bak > 0 and r.backup_material is None:
            raise ValueError("roof.backup_material is required when roof.backup > 0")
        fl_t, fl_bak = fl.thickness.metres(), fl.backup.metres()
        if fl_t <= 0 or fl_bak < 0:
            raise ValueError("floor.thickness must be positive")
        if fl_bak > 0 and fl.backup_material is None:
            raise ValueError("floor.backup_material is required when floor.backup > 0")

        dw = width if d.width is None else d.width.metres()
        dh = height if d.height is None else d.height.metres()
        dt, dbak = d.thickness.metres(), d.backup.metres()
        if min(dw, dh, dt) <= 0 or dbak < 0 or dw > width + 1e-6 or dh > height + 1e-6:
            raise ValueError("door must fit chamber opening and have positive thickness")
        if dbak > 0 and d.backup_material is None:
            raise ValueError("door.backup_material is required when door.backup > 0")
        door_hinged = False if d.hinged is None else bool(d.hinged.count())
        door_gasket = 0.0 if d.gasket is None else d.gasket.metres()
        if door_gasket < 0.0:
            raise ValueError("door.gasket thickness must be non-negative")

        el = kiln.elements
        power = (
            el.power.metres() if False else float(el.power.quantity("[power]").to("W").magnitude)
        )
        voltage = float(el.voltage.quantity("[electric_potential]").to("V").magnitude)
        phase = el.phase.count()
        cnt = el.count.count()
        ser = el.in_series.count()
        gauge = el.wire_gauge.count()
        cratio = el.coil_ratio.number()
        if power <= 0 or voltage <= 0 or phase not in (1, 3):
            raise ValueError("elements power/voltage must be positive and phase must be 1 or 3")
        if cnt < 1 or ser < 1 or cnt % ser != 0:
            raise ValueError("elements.count must be a positive multiple of elements.in_series")
        branches = cnt // ser
        if phase == 3 and branches % 3 != 0:
            raise ValueError("3-phase delta supply requires parallel branches divisible by 3")
        walls_in = tuple(w.text().strip().lower() for w in el.heated_walls)
        if (
            not walls_in
            or any(w not in VALID_WALLS for w in walls_in)
            or len(set(walls_in)) != len(walls_in)
        ):
            raise ValueError(f"heated_walls must be distinct names in {sorted(VALID_WALLS)}")

        peeps_cnt = 0 if kiln.peeps is None else kiln.peeps.count.count()
        peep_d = 0.0 if kiln.peeps is None else kiln.peeps.diameter.metres()
        if peeps_cnt < 0 or (peeps_cnt > 0 and peep_d <= 0):
            raise ValueError("peeps.diameter must be positive when peeps.count > 0")

        f_ang = angle(kiln.frame.angle.text())
        return BoxElectricGeometry(
            brick_length=bl,
            brick_width=bw,
            brick_thickness=bt,
            width=width,
            depth=depth,
            height=height,
            wall=wall,
            backup=backup,
            car=car,
            roof_thickness=roof_t,
            roof_backup=roof_bak,
            floor=fl_t,
            floor_backup=fl_bak,
            door_width=dw,
            door_height=dh,
            door_thickness=dt,
            door_backup=dbak,
            power=power,
            voltage=voltage,
            phase=phase,
            coil_count=cnt,
            in_series=ser,
            alloy=el.alloy.text(),
            wire_gauge=gauge,
            coil_ratio=cratio,
            heated_walls=walls_in,
            peeps_count=peeps_cnt,
            peep_diameter=peep_d,
            frame_angle=f_ang,
            door_hinged=door_hinged,
            door_gasket=door_gasket,
        )

    @property
    def total_wall(self) -> float:
        return self.wall + self.backup

    @property
    def total_roof(self) -> float:
        return self.roof_thickness + self.roof_backup

    @property
    def total_floor(self) -> float:
        return self.floor + self.floor_backup

    @property
    def total_door(self) -> float:
        return self.door_thickness + self.door_backup

    @property
    def front_extent(self) -> float:
        return max(self.total_wall, self.total_door + self.door_gasket)

    @property
    def outside_width(self) -> float:
        return self.width + 2 * self.total_wall

    @property
    def body_depth(self) -> float:
        return self.depth + self.front_extent + self.total_wall

    @property
    def top(self) -> float:
        return self.height + self.total_roof

    @property
    def bottom(self) -> float:
        return -self.total_floor

    @property
    def chamber_volume(self) -> float:
        return self.width * self.depth * self.height

    @property
    def heated_area(self) -> float:
        area = 0.0
        for w in self.heated_walls:
            area += (self.depth if w in ("left", "right") else self.width) * self.height
        return area

    @property
    def frame_steel(self) -> tuple[Member, ...]:
        a = self.frame_angle
        w2 = self.outside_width / 2
        y0, y1 = -self.front_extent, self.depth + self.total_wall
        z0, z1 = self.bottom, self.top
        h = z1 - z0
        return (
            Member("front left post", "corner", a, (-w2, y0, z0), "z", h, (-1, -1)),
            Member("front right post", "corner", a, (w2, y0, z0), "z", h, (1, -1)),
            Member("back left post", "corner", a, (-w2, y1, z0), "z", h, (-1, 1)),
            Member("back right post", "corner", a, (w2, y1, z0), "z", h, (1, 1)),
            Member("front top rail", "tie", a, (-w2, y0, z1), "x", self.outside_width, (-1, 1)),
            Member("back top rail", "tie", a, (-w2, y1, z1), "x", self.outside_width, (1, 1)),
            Member("left top rail", "tie", a, (-w2, y0, z1), "y", self.body_depth, (-1, 1)),
            Member("right top rail", "tie", a, (w2, y0, z1), "y", self.body_depth, (1, 1)),
            Member("front bottom rail", "tie", a, (-w2, y0, z0), "x", self.outside_width, (-1, -1)),
            Member("back bottom rail", "tie", a, (-w2, y1, z0), "x", self.outside_width, (1, -1)),
            Member("left bottom rail", "tie", a, (-w2, y0, z0), "y", self.body_depth, (-1, -1)),
            Member("right bottom rail", "tie", a, (w2, y0, z0), "y", self.body_depth, (1, -1)),
        )


BoxElectricSolid = Solid[BoxElectricGeometry]


def _cap_top(bricks: Sequence[laid.Brick], z_top: float) -> list[laid.Brick]:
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


def build(kiln: BoxElectricKiln) -> BoxElectricSolid:
    """Build brick-by-brick IFB box electric kiln + backup + door + angle-iron frame."""
    g = BoxElectricGeometry.of(kiln)
    w_mat = kiln.chamber.material.text()
    fl_mat = kiln.floor.material.text()
    rf_mat = kiln.roof.material.text()
    d_mat = kiln.door.material.text()

    y0 = -g.front_extent
    y1 = g.depth + g.total_wall
    hw = g.width / 2
    out_hw = g.outside_width / 2
    parts: list[KilnPart] = []

    # 1. Floor slab (+ optional backup)
    parts.append(
        KilnPart("floor slab", "floor", fl_mat, box((-out_hw, y0, -g.floor), (out_hw, y1, 0.0)))
    )
    if g.floor_backup > laid.HAIR and kiln.floor.backup_material is not None:
        parts.append(
            KilnPart(
                "floor backup",
                "floor-backup",
                kiln.floor.backup_material.text(),
                box((-out_hw, y0, -g.total_floor), (out_hw, y1, -g.floor)),
            )
        )

    # 2. Left, right, and back walls (coursed IFB hot face + optional backup)
    courses = max(1, math.ceil(g.height / g.brick_thickness))
    hot_shape = _wall_shape(g.wall, g.brick_length, g.brick_width, g.brick_thickness)
    left_hot = _cap_top(
        laid.wall_courses(
            "left-wall",
            courses,
            w_mat,
            "y",
            0.0,
            g.depth + g.wall,
            -hw - g.wall,
            0.0,
            shape=hot_shape,
        ),
        g.height,
    )
    right_hot = _cap_top(
        laid.wall_courses(
            "right-wall", courses, w_mat, "y", 0.0, g.depth + g.wall, hw, 0.0, shape=hot_shape
        ),
        g.height,
    )
    back_hot = _cap_top(
        laid.wall_courses("back-wall", courses, w_mat, "x", -hw, hw, g.depth, 0.0, shape=hot_shape),
        g.height,
    )
    parts += (
        _laid_parts(left_hot, "wall")
        + _laid_parts(right_hot, "wall")
        + _laid_parts(back_hot, "wall")
    )

    # Extend side cheeks forward alongside the door recess [-front_extent, 0]
    parts.append(
        KilnPart(
            "left front jamb", "wall", w_mat, box((-hw - g.wall, y0, 0.0), (-hw, 0.0, g.height))
        )
    )
    parts.append(
        KilnPart(
            "right front jamb", "wall", w_mat, box((hw, y0, 0.0), (hw + g.wall, 0.0, g.height))
        )
    )

    if g.backup > laid.HAIR and kiln.chamber.backup_material is not None:
        bak_mat = kiln.chamber.backup_material.text()
        parts.append(
            KilnPart(
                "left wall backup",
                "wall-backup",
                bak_mat,
                box((-out_hw, y0, 0.0), (-hw - g.wall, y1, g.height)),
            )
        )
        parts.append(
            KilnPart(
                "right wall backup",
                "wall-backup",
                bak_mat,
                box((hw + g.wall, y0, 0.0), (out_hw, y1, g.height)),
            )
        )
        parts.append(
            KilnPart(
                "back wall backup",
                "wall-backup",
                bak_mat,
                box((-hw - g.wall, g.depth + g.wall, 0.0), (hw + g.wall, y1, g.height)),
            )
        )

    # 3. Coursed door (+ optional door backup, + optional peep holes)
    door_shape = _wall_shape(g.door_thickness, g.brick_length, g.brick_width, g.brick_thickness)
    door_bricks = _cap_top(
        laid.wall_courses(
            "door",
            courses,
            d_mat,
            "x",
            -g.door_width / 2,
            g.door_width / 2,
            -g.door_thickness - g.door_gasket,
            0.0,
            shape=door_shape,
        ),
        g.door_height,
    )
    door_parts = _laid_parts(door_bricks, "door")
    if g.peeps_count > 0:
        r_peep = g.peep_diameter / 2
        zs = [g.height * (i + 1) / (g.peeps_count + 1) for i in range(g.peeps_count)]
        trimmed_door: list[KilnPart] = []
        for dp in door_parts:
            sol = dp.solid
            for pz in zs:
                hole = cylinder_at(
                    (0.0, -g.total_door - g.door_gasket - 0.1, pz),
                    (0.0, 1.0, 0.0),
                    r_peep,
                    g.total_door + 0.2,
                )
                sol = less(sol, hole)
            trimmed_door.append(KilnPart(dp.name, dp.kind, dp.material, sol))
        door_parts = trimmed_door
    parts += door_parts
    if g.door_backup > laid.HAIR and kiln.door.backup_material is not None:
        db_sol = box(
            (-g.door_width / 2, -g.total_door - g.door_gasket, 0.0),
            (g.door_width / 2, -g.door_thickness - g.door_gasket, g.door_height),
        )
        if g.peeps_count > 0:
            r_peep = g.peep_diameter / 2
            for i in range(g.peeps_count):
                pz = g.height * (i + 1) / (g.peeps_count + 1)
                db_sol = less(
                    db_sol,
                    cylinder_at(
                        (0.0, -g.total_door - g.door_gasket - 0.1, pz),
                        (0.0, 1.0, 0.0),
                        r_peep,
                        g.total_door + 0.2,
                    ),
                )
        parts.append(KilnPart("door backup", "door", kiln.door.backup_material.text(), db_sol))

    # 4. Flat roof lid (+ optional backup)
    parts.append(
        KilnPart(
            "roof slab",
            "lid",
            rf_mat,
            box((-out_hw, y0, g.height), (out_hw, y1, g.height + g.roof_thickness)),
        )
    )
    if g.roof_backup > laid.HAIR and kiln.roof.backup_material is not None:
        parts.append(
            KilnPart(
                "roof backup",
                "arch-backup",
                kiln.roof.backup_material.text(),
                box((-out_hw, y0, g.height + g.roof_thickness), (out_hw, y1, g.top)),
            )
        )

    # 5. Perimeter steel angle-iron frame (Olsen p.248)
    for m in g.frame_steel:
        parts.append(KilnPart(m.name, "steel", m.section.name, m.solid))
    if g.door_hinged or g.door_gasket > laid.HAIR:
        y_face = -(g.total_door + g.door_gasket)
        hw_parts = doors.hinged_door_parts(
            x_hinge=-g.door_width / 2,
            x_latch=g.door_width / 2,
            y_face=y_face,
            y_jamb=0.0,
            z_low=0.0,
            z_high=g.door_height,
            hinge_zs=(0.18 * g.door_height, 0.50 * g.door_height, 0.82 * g.door_height)
            if g.door_hinged
            else (),
            latch_zs=(0.30 * g.door_height, 0.70 * g.door_height) if g.door_hinged else (),
            hinge_length_m=min(9.0 * IN, 0.25 * g.door_height),
            gasket_thickness_m=g.door_gasket,
        )
        parts += hw_parts

    return Solid(g, tuple(parts))
