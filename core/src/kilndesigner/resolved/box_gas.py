"""A box gas kiln: four walls, a sprung arch, a raised floor over exit-flue channels.

The model, its geometry and its solid. The kiln is a rectangular chamber under one sprung arch
that spans its width. Burners fire through ports in the two side walls; the gases leave past the
front and back edges of the floor slab into channels under it. The front wall is the door.

The frame: x runs across the width, y from the front (the door, −y) to the back, z up, with the
floor slab's top at z = 0. Lengths here are metres.

Not modelled: the flue's way from the channels to the chimney, the chimney, salt ports, the
skewbacks the arch springs from, and the steel frame. The walls are drawn whole, not brick by
brick.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import build123d as bd
from pydantic import model_validator

from kilndesigner.resolved.model import Load, Rating, Site, Strict, Value
from kilndesigner.resolved.solid import MM, KilnPart, Solid, box, less


class BoxChamber(Strict):
    width: Value
    depth: Value
    height: Value  # the floor to the arch's springing line
    wall: Value
    material: Value


class Arch(Strict):
    rise: Value
    thickness: Value
    material: Value


class Hearth(Strict):
    """The floor: a slab standing clear of the front and back walls, over flue channels."""

    slab: Value
    gap: Value
    flues: Value
    flue_width: Value
    flue_height: Value
    base: Value  # the thickness under the channels
    material: Value


class Door(Strict):
    thickness: Value
    material: Value


class Setting(Strict):
    """The stacking space's plan; it runs from the floor to the arch line."""

    width: Value
    depth: Value


class Burners(Strict):
    fuel: Value
    model: Value  # a burner with published ratings (data/gas.yaml), one to a port
    pressure: Value  # the gas at the burners
    air_ratio: Value
    port_width: Value
    port_height: Value
    from_end: Value  # a port's centre from the end wall it is nearest
    left: list[Value]  # each port's height above the floor; the left wall's are near the front
    right: list[Value]  # the right wall's are near the back


class Flue(Strict):
    """The way out: a collecting channel under the back wall, a riser behind it, the chimney."""

    collector_width: Value
    collector_height: Value
    chimney_width: Value
    chimney_depth: Value
    chimney_height: Value  # the chimney's top above the chamber's floor
    route: Value  # how the channels reach the chimney


class SpyHoles(Strict):
    diameter: Value
    heights: list[Value]


class BrickShell(Strict):
    brick_emissivity: Value


class BoxPrinted(Strict):
    """What the source prints of the finished kiln: checks, never inputs."""

    outside_width: Value | None = None
    stacking: Value | None = None
    door_to_back: Value | None = None


class BoxGasKiln(Strict):
    schema_version: Literal[3]
    kind: Literal["box-gas"]
    name: str
    sources: dict[str, str]
    chamber: BoxChamber
    arch: Arch
    hearth: Hearth
    door: Door
    setting: Setting
    burners: Burners
    flue: Flue
    spy_holes: SpyHoles
    shell: BrickShell
    load: Load
    site: Site
    rating: Rating
    printed: BoxPrinted = BoxPrinted()

    @model_validator(mode="after")
    def _sources_exist(self) -> BoxGasKiln:
        for path, value in self.values():
            if value.source is not None and value.source not in self.sources:
                raise ValueError(f"{path}: source {value.source!r} is not in the file's sources")
        return self

    def values(self) -> list[tuple[str, Value]]:
        """Every value with its path, in the file's order."""
        out: list[tuple[str, Value]] = []
        for section, part in self:
            if not isinstance(part, Strict):
                continue
            for key, value in part:
                if isinstance(value, Value):
                    out.append((f"{section}.{key}", value))
                elif isinstance(value, list):
                    items: list[Value] = value
                    out += [(f"{section}.{key}[{i}]", v) for i, v in enumerate(items)]
        return out

    def choices(self) -> list[tuple[str, Value]]:
        """The values no source gives: what a reader must know was chosen."""
        return [(path, v) for path, v in self.values() if v.choice is not None]


@dataclass(frozen=True)
class Port:
    """A burner port's centre: which wall, how far behind the chamber's middle, how high (m)."""

    wall: Literal["left", "right"]
    y: float
    z: float


@dataclass(frozen=True)
class BoxGeometry:
    """The kiln's sizes, all worked from the model's values (m)."""

    width: float
    depth: float
    height: float
    wall: float
    door: float
    rise: float
    arch: float
    slab: float
    gap: float
    flues: int
    flue_width: float
    flue_height: float
    base: float
    setting_width: float
    setting_depth: float
    port_width: float
    port_height: float
    ports: tuple[Port, ...]
    spy_diameter: float
    spy_heights: tuple[float, ...]

    @staticmethod
    def of(kiln: BoxGasKiln) -> BoxGeometry:
        c, h, b = kiln.chamber, kiln.hearth, kiln.burners
        depth = c.depth.metres()
        inset = depth / 2 - b.from_end.metres()
        ports = tuple(Port("left", -inset, v.metres()) for v in b.left) + tuple(
            Port("right", inset, v.metres()) for v in b.right
        )
        g = BoxGeometry(
            width=c.width.metres(),
            depth=depth,
            height=c.height.metres(),
            wall=c.wall.metres(),
            door=kiln.door.thickness.metres(),
            rise=kiln.arch.rise.metres(),
            arch=kiln.arch.thickness.metres(),
            slab=h.slab.metres(),
            gap=h.gap.metres(),
            flues=h.flues.count(),
            flue_width=h.flue_width.metres(),
            flue_height=h.flue_height.metres(),
            base=h.base.metres(),
            setting_width=kiln.setting.width.metres(),
            setting_depth=kiln.setting.depth.metres(),
            port_width=b.port_width.metres(),
            port_height=b.port_height.metres(),
            ports=ports,
            spy_diameter=kiln.spy_holes.diameter.metres(),
            spy_heights=tuple(v.metres() for v in kiln.spy_holes.heights),
        )
        if not 0 < g.rise <= g.width / 2:
            raise ValueError("a sprung arch rises more than nothing and no more than half its span")
        if 2 * g.gap >= g.depth:
            raise ValueError("the floor slab's gaps leave no slab")
        if g.flues < 1 or g.flues * g.flue_width >= g.width:
            raise ValueError("the exit flues don't fit across the chamber with brick between them")
        if g.setting_width > g.width or g.setting_depth > g.depth:
            raise ValueError("the setting is bigger than the chamber")
        for port in g.ports:
            if port.z - g.port_height / 2 <= 0 or port.z + g.port_height / 2 >= g.height:
                raise ValueError("a burner port must lie between the floor and the arch line")
            if abs(port.y) + g.port_width / 2 >= g.depth / 2:
                raise ValueError("a burner port runs into an end wall")
        for z in g.spy_heights:
            if z - g.spy_diameter / 2 <= 0 or z + g.spy_diameter / 2 >= g.height:
                raise ValueError("a spy hole must lie between the floor and the arch line")
        return g

    @property
    def outside_width(self) -> float:
        return self.width + 2 * self.wall

    @property
    def outside_depth(self) -> float:
        """The door's outside face to the back wall's."""
        return self.door + self.depth + self.wall

    @property
    def front(self) -> float:
        """y of the door's outside face."""
        return -self.depth / 2 - self.door

    @property
    def back(self) -> float:
        """y of the back wall's outside face."""
        return self.depth / 2 + self.wall

    @property
    def radius(self) -> float:
        """The arch's inside radius: a chord of the span with the rise as its sagitta."""
        return (self.width**2 / 4 + self.rise**2) / (2 * self.rise)

    @property
    def half_angle(self) -> float:
        """The angle from the crown to a springing, at the arch's centre."""
        return math.asin(self.width / (2 * self.radius))

    @property
    def arch_centre(self) -> float:
        """z of the arch's centre."""
        return self.height + self.rise - self.radius

    @property
    def crown(self) -> float:
        """z of the arch's outside at the crown: the top of the brickwork."""
        return self.height + self.rise + self.arch

    @property
    def bottom(self) -> float:
        """z of the base's underside."""
        return -(self.slab + self.flue_height + self.base)

    @property
    def segment_area(self) -> float:
        """The area between the arch line and the arch's inside (m²)."""
        r, t = self.radius, self.half_angle
        return r**2 * (t - math.sin(t) * math.cos(t))

    @property
    def arch_length(self) -> float:
        """The arch's inside, round the curve from springing to springing."""
        return 2 * self.radius * self.half_angle

    @property
    def chamber_volume(self) -> float:
        return (self.width * self.height + self.segment_area) * self.depth

    @property
    def setting_volume(self) -> float:
        return self.setting_width * self.setting_depth * self.height

    @property
    def flue_centres(self) -> tuple[float, ...]:
        """x of each exit-flue channel, spread evenly across the chamber."""
        share = self.width / self.flues
        return tuple(-self.width / 2 + (i + 0.5) * share for i in range(self.flues))

    @property
    def arch_volume(self) -> float:
        return self.half_angle * ((self.radius + self.arch) ** 2 - self.radius**2) * self.depth


BoxSolid = Solid[BoxGeometry]  # parts kinds: wall, door, arch, floor, base


def _arch(g: BoxGeometry) -> bd.Part:
    """The arch: the ring between its inside and outside radii, cut off on the radial lines
    through the two springings, run the chamber's depth."""
    turn = bd.Pos(0, 0, g.arch_centre * MM) * bd.Rot(90, 0, 0)
    ring = less(
        turn * bd.Cylinder((g.radius + g.arch) * MM, g.depth * MM),
        turn * bd.Cylinder(g.radius * MM, 2 * g.depth * MM),
    )
    reach = 2 * (g.radius + g.arch)
    dx, dz = reach * math.sin(g.half_angle), reach * math.cos(g.half_angle)
    # A triangle in the plane across the kiln, drawn in plan and turned up on edge
    wedge = turn * (
        bd.Pos(0, 0, -g.depth * MM)
        * bd.extrude(
            bd.make_face(bd.Polyline((0, 0), (dx * MM, dz * MM), (-dx * MM, dz * MM), close=True)),
            amount=2 * g.depth * MM,
        )
    )
    arch = ring & wedge
    assert isinstance(arch, bd.Part)
    return arch


def build(kiln: BoxGasKiln) -> BoxSolid:
    """The kiln's solid: base, floor slab, three walls, the door and the arch."""
    g = BoxGeometry.of(kiln)
    half, out = g.width / 2, g.outside_width / 2
    wall_material = kiln.chamber.material.text()
    hearth_material = kiln.hearth.material.text()

    base = box((-out, g.front, g.bottom), (out, g.back, -g.slab))
    for x in g.flue_centres:
        base = less(
            base,
            box(
                (x - g.flue_width / 2, -g.depth / 2, -g.slab - g.flue_height),
                (x + g.flue_width / 2, g.depth / 2, -g.slab),
            ),
        )
    slab = box((-half, -g.depth / 2 + g.gap, -g.slab), (half, g.depth / 2 - g.gap, 0.0))

    sides: dict[str, bd.Part] = {
        "left": box((-out, -g.depth / 2, -g.slab), (-half, g.depth / 2, g.height)),
        "right": box((half, -g.depth / 2, -g.slab), (out, g.depth / 2, g.height)),
    }
    for port in g.ports:
        x0, x1 = (-out - g.wall, 0.0) if port.wall == "left" else (0.0, out + g.wall)
        sides[port.wall] = less(
            sides[port.wall],
            box(
                (x0, port.y - g.port_width / 2, port.z - g.port_height / 2),
                (x1, port.y + g.port_width / 2, port.z + g.port_height / 2),
            ),
        )
    back = box((-out, g.depth / 2, -g.slab), (out, g.back, g.crown))
    door = box((-out, g.front, -g.slab), (out, -g.depth / 2, g.crown))
    for z in g.spy_heights:
        hole = (
            bd.Pos(0, (g.front + g.door / 2) * MM, z * MM)
            * bd.Rot(90, 0, 0)
            * bd.Cylinder(g.spy_diameter / 2 * MM, 2 * g.door * MM)
        )
        door = less(door, hole)
    return Solid(
        g,
        (
            KilnPart("base", "base", hearth_material, base),
            KilnPart("floor slab", "floor", hearth_material, slab),
            KilnPart("left wall", "wall", wall_material, sides["left"]),
            KilnPart("right wall", "wall", wall_material, sides["right"]),
            KilnPart("back wall", "wall", wall_material, back),
            KilnPart("door", "door", kiln.door.material.text(), door),
            KilnPart("arch", "arch", kiln.arch.material.text(), _arch(g)),
        ),
    )
