"""An updraft car kiln: a brick box over a car, fired up through the floor, flued at the crown.

The model, its geometry and its solid, after Olsen's photograph of the 50 cu ft car kiln (The
Kiln Book, 4th ed., Fig. 6-61), the owner's reading of it (docs/modeling/olsen-kit-50-figures.md)
and Olsen's rules for updraft kilns (pp.170-174).

**The walls** are two layers (Olsen's Table 1-12): a hot face and a backup outside it. The side
walls run from the front face to the back; the back wall closes between them, built up under
the arch.

**The front.** The front wall is one brick long through its thickness, its courses turned
alternately (the owner). The door opening through it is narrower than the chamber: the car
passes it exactly, and the wall standing in at each side is what the door seals on. A face arch
of long bricks spans the opening, lower than the chamber's arch. It springs from the opening's
top inside corners, and its seat in each jamb runs up and out from that corner (the owner), so
the ring fans wider than the opening. The wall's level top is the top of that ring; the chamber
arch's backup shows over it as a low mound, as in the photograph.

**The arch** spans the chamber's width on skewbacks (p.53), its hot ring under a backup ring,
from the front wall's inside to the back wall's outside.

**The floor.** The car's deck fills the middle, as wide as the opening, from the front face to
the back wall. Each side of it a fixed hearth carries the burner ports, bored straight up
(Fig. 6-63's side channels). Both are a hot layer on a backup layer.

**The way out.** Rectangular exit flues through the arch's key-brick row (Fig. 6-68), under a
damper slab lying on the crown, drawn pushed aside: open.

**The door** is a flat slab hung outside. Its left edge is flush with the kiln's left side. On
the right the brick is carried forward as an extension as thick as the door, so the closed door
and the right side are flush (the owner).

The frame: x runs across the width (the kiln's right is +x), y from the front wall's inside (0)
to the back, z up from the floor's top. Lengths here are metres.

Not modelled: the steel frame and the steel over the extension, the car's undercarriage and
track, the clearance round the car, the hood and stack over the damper, the flat platform the
damper slides on, the burners themselves, mortar joints, and bricks one by one.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import build123d as bd
from pydantic import model_validator

from kilndesigner.resolved.model import Load, Rating, Site, Strict, Value
from kilndesigner.resolved.solid import MM, KilnPart, Solid, box, less


class CarChamber(Strict):
    width: Value
    depth: Value  # the front wall's inside to the back wall's
    height: Value  # the floor to the arch's springing line
    wall: Value  # the hot face
    backup: Value
    material: Value
    backup_material: Value


class Opening(Strict):
    """The door opening through the front wall, and the face arch over it."""

    width: Value
    height: Value  # the floor to the face arch's springing line
    rise: Value
    ring: Value  # the face arch's bricks, radially
    skew: Value  # degrees from plumb: the seat cut in each jamb from the opening's top corner
    reveal: Value  # the front wall's thickness: how far the jamb goes in


class CarArch(Strict):
    rise: Value
    thickness: Value
    backup: Value
    lip: Value  # the skewback's sloping face starts this far back from the wall's inside edge
    material: Value
    backup_material: Value


class Floor(Strict):
    """The car's deck and the fixed hearths beside it."""

    thickness: Value
    backup: Value
    material: Value
    backup_material: Value


class CarDoor(Strict):
    thickness: Value
    extension: Value  # the brick carried forward at the right, across the kiln
    below: Value  # how far the door reaches below the floor's top
    material: Value


class CarSetting(Strict):
    width: Value
    depth: Value
    height: Value


class FloorBurners(Strict):
    fuel: Value
    firing_rate: Value  # the heat put in at full fire, for each cubic foot of chamber
    air_ratio: Value
    per_side: Value
    port_diameter: Value
    from_end: Value  # the first and last ports' centres from the chamber's ends


class ExitFlues(Strict):
    count: Value
    width: Value  # across the kiln
    length: Value  # along the crown
    damper_thickness: Value
    damper_material: Value


class CarShell(Strict):
    brick_emissivity: Value


class CarPrinted(Strict):
    """What the source prints: checks, never inputs."""

    exit_flue_area: Value | None = None
    stacking: Value | None = None


class UpdraftCarKiln(Strict):
    schema_version: Literal[3]
    kind: Literal["updraft-car"]
    name: str
    sources: dict[str, str]
    chamber: CarChamber
    opening: Opening
    arch: CarArch
    floor: Floor
    door: CarDoor
    setting: CarSetting
    burners: FloorBurners
    flues: ExitFlues
    shell: CarShell
    load: Load
    site: Site
    rating: Rating
    printed: CarPrinted = CarPrinted()

    @model_validator(mode="after")
    def _sources_exist(self) -> UpdraftCarKiln:
        for path, value in self.values():
            if value.source is not None and value.source not in self.sources:
                raise ValueError(f"{path}: source {value.source!r} is not in the file's sources")
        return self

    def values(self) -> list[tuple[str, Value]]:
        """Every value with its path, in the file's order."""
        out: list[tuple[str, Value]] = []
        for section, part in self:
            if isinstance(part, Strict):
                out += [(f"{section}.{k}", v) for k, v in part if isinstance(v, Value)]
        return out

    def choices(self) -> list[tuple[str, Value]]:
        """The values no source gives: what a reader must know was chosen."""
        return [(path, v) for path, v in self.values() if v.choice is not None]


@dataclass(frozen=True)
class Curve:
    """A sprung arch's inside: a chord of the span with the rise as its sagitta (m)."""

    span: float
    springing: float  # z of the springing line
    rise: float

    @property
    def radius(self) -> float:
        return (self.span**2 / 4 + self.rise**2) / (2 * self.rise)

    @property
    def half_angle(self) -> float:
        """The angle from the crown to a springing, at the centre."""
        return math.asin(self.span / (2 * self.radius))

    @property
    def centre(self) -> float:
        """z of the centre."""
        return self.springing + self.rise - self.radius

    @property
    def segment_area(self) -> float:
        """The area between the springing line and the curve (m²)."""
        r, t = self.radius, self.half_angle
        return r**2 * (t - math.sin(t) * math.cos(t))

    def inside(self, x: float) -> float:
        """z of the curve above a point x from the centre line."""
        return self.centre + math.sqrt(self.radius**2 - x**2)


@dataclass(frozen=True)
class CarGeometry:
    """The kiln's sizes, all worked from the model's values (m)."""

    width: float
    depth: float
    height: float
    wall: float
    backup: float
    opening: float
    opening_height: float
    opening_rise: float
    ring: float
    door_skew: float  # radians from plumb
    reveal: float
    rise: float
    arch: float
    arch_backup: float
    lip: float
    floor: float
    floor_backup: float
    door: float
    extension: float
    below: float
    setting_width: float
    setting_depth: float
    setting_height: float
    per_side: int
    port_diameter: float
    from_end: float
    flues: int
    flue_width: float
    flue_length: float
    damper: float

    @staticmethod
    def of(kiln: UpdraftCarKiln) -> CarGeometry:
        c, o, a, f = kiln.chamber, kiln.opening, kiln.arch, kiln.floor
        g = CarGeometry(
            width=c.width.metres(),
            depth=c.depth.metres(),
            height=c.height.metres(),
            wall=c.wall.metres(),
            backup=c.backup.metres(),
            opening=o.width.metres(),
            opening_height=o.height.metres(),
            opening_rise=o.rise.metres(),
            ring=o.ring.metres(),
            door_skew=math.radians(o.skew.number()),
            reveal=o.reveal.metres(),
            rise=a.rise.metres(),
            arch=a.thickness.metres(),
            arch_backup=a.backup.metres(),
            lip=a.lip.metres(),
            floor=f.thickness.metres(),
            floor_backup=f.backup.metres(),
            door=kiln.door.thickness.metres(),
            extension=kiln.door.extension.metres(),
            below=kiln.door.below.metres(),
            setting_width=kiln.setting.width.metres(),
            setting_depth=kiln.setting.depth.metres(),
            setting_height=kiln.setting.height.metres(),
            per_side=kiln.burners.per_side.count(),
            port_diameter=kiln.burners.port_diameter.metres(),
            from_end=kiln.burners.from_end.metres(),
            flues=kiln.flues.count.count(),
            flue_width=kiln.flues.width.metres(),
            flue_length=kiln.flues.length.metres(),
            damper=kiln.flues.damper_thickness.metres(),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        """Say why, rather than build a kiln that can't stand or can't be fired."""
        if not 0 < self.rise <= self.width / 2 or not 0 < self.opening_rise <= self.opening / 2:
            raise ValueError("a sprung arch rises more than nothing and no more than half its span")
        if self.opening >= self.width:
            raise ValueError(
                "the door opening must be narrower than the chamber: the wall standing in at "
                "each side is what the door seals on"
            )
        if self.height <= self.opening_height or self.rise <= self.opening_rise:
            raise ValueError(
                "the chamber's arch must spring higher and rise more than the door's arch (the "
                "owner's reading of Fig. 6-61)"
            )
        if not self.door_curve.half_angle <= self.door_skew < math.pi / 2:
            raise ValueError(
                "the door arch's seat in the jamb can't be steeper than the arch's own joint at "
                "the springing, nor level"
            )
        if self.ring_corner[0] > self.outside_width / 2:
            raise ValueError("the door arch's ring spreads wider than the kiln's face")
        if self.front_top < self.height + self.rise:
            raise ValueError("the front wall must stand as high as the chamber arch's inside")
        if self.lip <= 0:
            raise ValueError(
                "the arch's first brick must rest on the wall: a skewback that starts at the "
                "wall's inside edge is Olsen's bad design (p.53, Fig. 2-38)"
            )
        if self.heel[0] >= self.outside_width / 2:
            raise ValueError(
                "the skewback doesn't fit on the wall: a smaller lip or a thicker wall"
            )
        if not 0 < self.extension < self.wall_thickness + self.ledge:
            raise ValueError("the door's extension must leave the door lapping the opening")
        if (
            self.setting_width > self.opening
            or self.setting_height > self.opening_height
            or self.setting_depth > self.depth
        ):
            raise ValueError(
                "the setting rides in on the car: it must pass the door opening and fit the "
                "chamber's depth"
            )
        if self.per_side < 1 or self.port_diameter >= self.ledge:
            raise ValueError("the burner ports don't fit the hearth beside the car")
        if not self.port_diameter / 2 < self.from_end < self.depth / 2:
            raise ValueError("the end burner ports must open into the chamber")
        if self.flues < 1 or self.flues * self.flue_length >= self.depth:
            raise ValueError("the exit flues don't fit along the crown")
        if self.flue_width >= self.width / 2:
            raise ValueError("an exit flue belongs in the arch's key-brick row (Fig. 6-68)")

    # --- the outline ---------------------------------------------------------------------------

    @property
    def half(self) -> float:
        return self.width / 2

    @property
    def half_opening(self) -> float:
        return self.opening / 2

    @property
    def ledge(self) -> float:
        """The fixed hearth each side of the car, and the wall standing in beside the opening."""
        return (self.width - self.opening) / 2

    @property
    def wall_thickness(self) -> float:
        return self.wall + self.backup

    @property
    def outside_width(self) -> float:
        return self.width + 2 * self.wall_thickness

    @property
    def face(self) -> float:
        """y of the face the door closes on."""
        return -self.reveal

    @property
    def front(self) -> float:
        """y of the door's outside."""
        return -self.reveal - self.door

    @property
    def back(self) -> float:
        """y of the back wall's outside."""
        return self.depth + self.wall_thickness

    @property
    def bottom(self) -> float:
        """z of the floor's underside."""
        return -(self.floor + self.floor_backup)

    @property
    def curve(self) -> Curve:
        """The chamber arch's inside."""
        return Curve(self.width, self.height, self.rise)

    @property
    def door_curve(self) -> Curve:
        """The face arch's inside."""
        return Curve(self.opening, self.opening_height, self.opening_rise)

    @property
    def arch_thickness(self) -> float:
        return self.arch + self.arch_backup

    @property
    def top(self) -> float:
        """z of the arch's outside at the crown."""
        return self.height + self.rise + self.arch_thickness

    @property
    def front_top(self) -> float:
        """z of the front wall's level top, and the door's: the top of the door arch's ring,
        where the photograph shows the steel across the face."""
        return self.opening_height + self.opening_rise + self.ring

    @property
    def ring_corner(self) -> tuple[float, float]:
        """(x, z) where the right jamb's seat meets the outside of the door arch's ring: the
        line from the opening's top corner, leaning the skew from plumb, cut by that circle."""
        c = self.door_curve
        px, pz = self.half_opening, c.springing - c.centre
        dx, dz = math.sin(self.door_skew), math.cos(self.door_skew)
        along = px * dx + pz * dz
        t = -along + math.sqrt(along**2 - (px**2 + pz**2 - (c.radius + self.ring) ** 2))
        return px + t * dx, c.springing + t * dz

    @property
    def skew_angle(self) -> float:
        """The angle from the crown to a skewback's sloping face, at the arch's centre."""
        c = self.curve
        return math.atan((self.half + self.lip) / (c.radius * math.cos(c.half_angle)))

    @property
    def toe(self) -> tuple[float, float]:
        """(x, z) where the right skewback's sloping face meets the wall's top."""
        return self.half + self.lip, self.height

    @property
    def heel(self) -> tuple[float, float]:
        """(x, z) where the right skewback's sloping face meets the arch's outside."""
        c = self.curve
        r = c.radius + self.arch_thickness
        return r * math.sin(self.skew_angle), c.centre + r * math.cos(self.skew_angle)

    # --- the spaces and the ports ------------------------------------------------------------

    @property
    def chamber_volume(self) -> float:
        """The space the burners heat: the chamber and the door opening's throat."""
        chamber = (self.width * self.height + self.curve.segment_area) * self.depth
        throat = self.opening * self.opening_height + self.door_curve.segment_area
        return chamber + throat * self.reveal

    @property
    def setting_volume(self) -> float:
        return self.setting_width * self.setting_depth * self.setting_height

    @property
    def flue_area(self) -> float:
        """All the exit flues together (m²)."""
        return self.flues * self.flue_width * self.flue_length

    @property
    def port_rows(self) -> tuple[float, ...]:
        """y of each burner port, the same both sides."""
        if self.per_side == 1:
            return (self.depth / 2,)
        pitch = (self.depth - 2 * self.from_end) / (self.per_side - 1)
        return tuple(self.from_end + i * pitch for i in range(self.per_side))

    @property
    def port_x(self) -> float:
        """x of the right side's burner ports: the middle of the hearth beside the car."""
        return self.half_opening + self.ledge / 2

    @property
    def flue_rows(self) -> tuple[float, ...]:
        """y of each exit flue's centre, evenly along the crown."""
        pitch = self.depth / self.flues
        return tuple((i + 0.5) * pitch for i in range(self.flues))


CarSolid = Solid[CarGeometry]
"""Parts' kinds: floor, floor-backup, wall, wall-backup, front, face-arch, skewback, arch,
arch-backup, extension, door, damper."""


def _plus(a: bd.Part, b: bd.Part) -> bd.Part:
    out = a + b
    assert isinstance(out, bd.Part)
    return out


def _common(a: bd.Part, b: bd.Part) -> bd.Part:
    out = a & b
    assert isinstance(out, bd.Part)
    return out


def _profile(points: list[tuple[float, float]], y0: float, y1: float) -> bd.Part:
    """A shape drawn in the plane across the kiln, as (x, z) points (m), run from y0 to y1."""
    face = bd.make_face(bd.Polyline(*[(x * MM, z * MM) for x, z in points], close=True))
    # Drawn flat and stood up: the drawing's second axis becomes z, its height runs to −y
    return bd.Pos(0, y1 * MM, 0) * bd.Rot(90, 0, 0) * bd.extrude(face, amount=(y1 - y0) * MM)


def _barrel(curve: Curve, beyond: float, y0: float, y1: float) -> bd.Part:
    """A cylinder about an arch's axis, ``beyond`` outside its inside radius, from y0 to y1."""
    return (
        bd.Pos(0, (y0 + y1) / 2 * MM, curve.centre * MM)
        * bd.Rot(90, 0, 0)
        * bd.Cylinder((curve.radius + beyond) * MM, (y1 - y0) * MM)
    )


def _face_arch(g: CarGeometry) -> bd.Part:
    """The door arch's ring through the front wall: between its inside and outside circles,
    ended each side by the seat that runs from the opening's top corner, leaning the skew."""
    c, y0, y1 = g.door_curve, g.face, 0.0
    ring = less(_barrel(c, g.ring, y0, y1), _barrel(c, 0.0, y0 - 1.0, y1 + 1.0))
    reach = 2 * (c.radius + g.ring)
    dx, dz = reach * math.sin(g.door_skew), reach * math.cos(g.door_skew)
    h, s = g.half_opening, c.springing
    return _common(ring, _profile([(h, s), (h + dx, s + dz), (-h - dx, s + dz), (-h, s)], y0, y1))


def _under(curve: Curve, half: float, top: float, y0: float, y1: float) -> bd.Part:
    """The space under an arch's inside and over its springing line, from y0 to y1."""
    above = box((-half, y0, curve.springing), (half, y1, top))
    return _common(_barrel(curve, 0.0, y0, y1), above)


def _arch_rings(g: CarGeometry) -> tuple[bd.Part, bd.Part]:
    """The arch's hot ring and its backup ring, their feet cut level on the walls, with the
    exit flues cut through both."""
    c, y0, y1 = g.curve, 0.0, g.back
    (tx, tz), reach = g.toe, 2 * (c.radius + g.arch_thickness)
    dx, dz = reach * math.sin(g.skew_angle), reach * math.cos(g.skew_angle)
    between = _profile([(tx, tz), (dx, c.centre + dz), (-dx, c.centre + dz), (-tx, tz)], y0, y1)
    bore = _barrel(c, 0.0, y0 - 1.0, y1 + 1.0)
    middle = _barrel(c, g.arch, y0 - 1.0, y1 + 1.0)
    hot = _common(less(_barrel(c, g.arch, y0, y1), bore), between)
    cold = _common(less(_barrel(c, g.arch_thickness, y0, y1), middle), between)
    for y in g.flue_rows:
        flue = box(
            (-g.flue_width / 2, y - g.flue_length / 2, g.height),
            (g.flue_width / 2, y + g.flue_length / 2, g.top + 1.0),
        )
        hot, cold = less(hot, flue), less(cold, flue)
    return hot, cold


def _skewback(g: CarGeometry, side: int) -> bd.Part:
    """A skewback: level on the wall, flush with its outside, its sloping face to the arch."""
    (tx, tz), (hx, hz) = g.toe, g.heel
    out = g.outside_width / 2
    points = [(tx, tz), (hx, hz), (out, hz), (out, tz)]
    return _profile([(side * x, z) for x, z in points], 0.0, g.back)


def _front(g: CarGeometry) -> tuple[bd.Part, bd.Part, bd.Part]:
    """The front wall's left and right halves, each between a side wall and the opening and
    across that side wall's top, and the face arch between them. The ring's top is the wall's
    top, so the halves meet only along the crown."""
    c, out = g.door_curve, g.outside_width / 2
    ring = _face_arch(g)
    under = _under(c, g.half_opening, g.front_top, g.face - 1.0, 1.0)
    halves: list[bd.Part] = []
    for side in (-1, 1):
        x0, x1 = sorted((side * g.half_opening, side * g.half))
        wall = box((x0, g.face, g.bottom), (x1, 0.0, g.height))
        x0, x1 = sorted((0.0, side * out))
        wall = _plus(wall, box((x0, g.face, g.height), (x1, 0.0, g.front_top)))
        halves.append(less(less(wall, under), ring))
    return halves[0], halves[1], ring


def _side_wall(g: CarGeometry, side: int) -> tuple[bd.Part, bd.Part]:
    """A side wall's hot face and its backup, from the front face to the back."""
    inner, mid, outer = g.half, g.half + g.wall, g.outside_width / 2
    x0, x1 = sorted((side * inner, side * mid))
    x2, x3 = sorted((side * mid, side * outer))
    return (
        box((x0, g.face, g.bottom), (x1, g.back, g.height)),
        box((x2, g.face, g.bottom), (x3, g.back, g.height)),
    )


def _back_wall(g: CarGeometry) -> tuple[bd.Part, bd.Part]:
    """The back wall's two layers between the side walls, built up under the arch."""
    layers: list[bd.Part] = []
    for y0, y1 in ((g.depth, g.depth + g.wall), (g.depth + g.wall, g.back)):
        wall = box((-g.half, y0, g.bottom), (g.half, y1, g.height))
        layers.append(_plus(wall, _under(g.curve, g.half, g.top, y0, y1)))
    return layers[0], layers[1]


def _floors(g: CarGeometry) -> list[tuple[str, bd.Part, bd.Part]]:
    """The car's deck and the two hearths: each a hot layer and its backup, the hearths bored
    for the burners."""
    out: list[tuple[str, bd.Part, bd.Part]] = []
    spans = (
        ("car deck", -g.half_opening, g.half_opening, g.face),
        ("left hearth", -g.half, -g.half_opening, 0.0),
        ("right hearth", g.half_opening, g.half, 0.0),
    )
    for name, x0, x1, y0 in spans:
        hot = box((x0, y0, -g.floor), (x1, g.depth, 0.0))
        cold = box((x0, y0, g.bottom), (x1, g.depth, -g.floor))
        if name != "car deck":
            x = math.copysign(g.port_x, x0 + x1)
            for y in g.port_rows:
                bore = bd.Pos(x * MM, y * MM, g.bottom / 2 * MM) * bd.Cylinder(
                    g.port_diameter / 2 * MM, -4 * g.bottom * MM
                )
                hot, cold = less(hot, bore), less(cold, bore)
        out.append((name, hot, cold))
    return out


def _door(g: CarGeometry) -> tuple[bd.Part, bd.Part]:
    """The door, flush with the kiln's left side, and the extension it closes against."""
    out = g.outside_width / 2
    door = box((-out, g.front, -g.below), (out - g.extension, g.face, g.front_top))
    extension = box((out - g.extension, g.front, g.bottom), (out, g.face, g.front_top))
    return door, extension


def _damper(g: CarGeometry) -> bd.Part:
    """The damper slab on the crown, pushed to the right of the flues: open."""
    x0 = g.flue_width / 2
    return box((x0, 0.0, g.top), (x0 + 2 * g.flue_width, g.depth, g.top + g.damper))


def build(kiln: UpdraftCarKiln) -> CarSolid:
    """The kiln's solid, part by part."""
    g = CarGeometry.of(kiln)
    hot, cold = kiln.chamber.material.text(), kiln.chamber.backup_material.text()
    floor, under = kiln.floor.material.text(), kiln.floor.backup_material.text()

    parts: list[KilnPart] = []
    for name, top, base in _floors(g):
        parts.append(KilnPart(name, "floor", floor, top))
        parts.append(KilnPart(f"{name} backup", "floor-backup", under, base))
    for side, name in ((-1, "left"), (1, "right")):
        face, backing = _side_wall(g, side)
        parts.append(KilnPart(f"{name} wall", "wall", hot, face))
        parts.append(KilnPart(f"{name} wall backup", "wall-backup", cold, backing))
    back, back_backing = _back_wall(g)
    front_left, front_right, face_arch = _front(g)
    ring, ring_backing = _arch_rings(g)
    door, extension = _door(g)
    parts += [
        KilnPart("back wall", "wall", hot, back),
        KilnPart("back wall backup", "wall-backup", cold, back_backing),
        KilnPart("front wall, left", "front", hot, front_left),
        KilnPart("front wall, right", "front", hot, front_right),
        KilnPart("door arch", "face-arch", hot, face_arch),
        KilnPart("left skewback", "skewback", hot, _skewback(g, -1)),
        KilnPart("right skewback", "skewback", hot, _skewback(g, 1)),
        KilnPart("arch", "arch", kiln.arch.material.text(), ring),
        KilnPart("arch backup", "arch-backup", kiln.arch.backup_material.text(), ring_backing),
        KilnPart("door extension", "extension", hot, extension),
        KilnPart("door", "door", kiln.door.material.text(), door),
        KilnPart("damper", "damper", kiln.flues.damper_material.text(), _damper(g)),
    ]
    return Solid(g, tuple(parts))
