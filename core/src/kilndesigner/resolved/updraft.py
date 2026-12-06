"""What Olsen's updraft kits share, whatever closes their front: the model's sections, the
geometry and the brickwork.

The Kiln Book, 4th ed., pp.170-174: a brick box of two-layer walls (Table 1-12) under a sprung
arch on skewbacks (p.53), fired up through the floor by a row of atmospheric burners each side
of the setting (Fig. 6-63), flued through the arch's key-brick row under a damper slab
(Fig. 6-68), in a frame of angle iron (Fig. 6-69). Two kilns are built on it: the car kiln
(``updraft_car``), with a front wall, an arched opening and a car, and the patent's frame
(``updraft_box``), with a fixed floor and a hinged door that is the whole front.
``updraft_kinds`` works on either.

The frame of reference: x runs across the width (the kiln's right is +x), y from the front of
the chamber (0) to the back, z up from the floor's top. Lengths here are metres.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import build123d as bd

from kilndesigner.resolved.model import Strict, Value
from kilndesigner.resolved.solid import MM, box, common, less, plus, profile
from kilndesigner.resolved.steel import Angle


class UpdraftChamber(Strict):
    width: Value
    depth: Value  # the front wall's inside to the back wall's
    height: Value  # the floor to the arch's springing line
    wall: Value  # the hot face
    backup: Value
    material: Value
    backup_material: Value


class UpdraftArch(Strict):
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


class UpdraftSetting(Strict):
    width: Value
    depth: Value
    height: Value


class FloorBurners(Strict):
    """Atmospheric (venturi) burners under the hearths, one to a port, firing straight up."""

    fuel: Value
    model: Value  # a venturi burner whose published ratings the library holds (data/gas.yaml)
    air_ratio: Value
    per_side: Value
    port_diameter: Value
    from_end: Value  # the first and last ports' centres from the chamber's ends
    tip_below: Value  # the burner's tip below the hearth's underside
    length: Value  # the burner's, tip to gas inlet
    head: Value  # its outside diameter
    manifold: Value  # the square tube under each row of burners, across its flats
    # The heat put in at full fire, for each cubic foot of chamber. Left out, full fire is
    # every burner at its published rating: what a maker's "gas requirements" adds up
    firing_rate: Value | None = None


class ExitFlues(Strict):
    count: Value
    width: Value  # across the kiln
    length: Value  # along the crown
    damper_thickness: Value
    damper_material: Value


class UpdraftShell(Strict):
    brick_emissivity: Value


class KitPrinted(Strict):
    """What the source prints: checks, never inputs."""

    exit_flue_area: Value | None = None
    stacking: Value | None = None
    # What the source prints of the wall's build-up alone, at one hot-face temperature
    wall_hot_face: Value | None = None
    wall_cold_face: Value | None = None
    wall_loss: Value | None = None  # through each unit of area
    wall_storage: Value | None = None  # in each unit of area, at that steady state
    # What the maker prints of the kit as sold
    outside_width: Value | None = None  # over the frame
    outside_depth: Value | None = None  # front to back, the door closed
    outside_height: Value | None = None  # the ground to the frame's top
    setting_width: Value | None = None  # the shelves abreast
    setting_depth: Value | None = None  # the shelves deep
    gas_input: Value | None = None  # the gas the kit asks for, as heat
    brick_weight: Value | None = None  # the insulating brick as shipped
    steel_weight: Value | None = None  # the frame, the burners and the rest as shipped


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


def shared_sizes(
    chamber: UpdraftChamber,
    arch: UpdraftArch,
    floor: Floor,
    setting: UpdraftSetting,
    burners: FloorBurners,
    flues: ExitFlues,
) -> dict[str, float | int]:
    """What every Olsen updraft's geometry takes from the sections its models share (m)."""
    return {
        "width": chamber.width.metres(),
        "depth": chamber.depth.metres(),
        "height": chamber.height.metres(),
        "wall": chamber.wall.metres(),
        "backup": chamber.backup.metres(),
        "rise": arch.rise.metres(),
        "arch": arch.thickness.metres(),
        "arch_backup": arch.backup.metres(),
        "lip": arch.lip.metres(),
        "floor": floor.thickness.metres(),
        "floor_backup": floor.backup.metres(),
        "setting_width": setting.width.metres(),
        "setting_depth": setting.depth.metres(),
        "setting_height": setting.height.metres(),
        "per_side": burners.per_side.count(),
        "port_diameter": burners.port_diameter.metres(),
        "from_end": burners.from_end.metres(),
        "flues": flues.count.count(),
        "flue_width": flues.width.metres(),
        "flue_length": flues.length.metres(),
        "damper": flues.damper_thickness.metres(),
        "tip_below": burners.tip_below.metres(),
        "burner_length": burners.length.metres(),
        "burner_head": burners.head.metres(),
        "manifold": burners.manifold.metres(),
    }


@dataclass(frozen=True)
class UpdraftGeometry:
    """What Olsen's updraft kits share, whatever closes their front: the box of two-layer
    walls, the sprung arch on skewbacks with the exit flues in its key-brick row, the floor's
    two layers, the burner ports up each side of the setting, and the frame's angles (m).

    The frame: x runs across the width (the kiln's right is +x), y from the front of the
    chamber (0) to the back, z up from the floor's top."""

    width: float
    depth: float
    height: float
    wall: float
    backup: float
    rise: float
    arch: float
    arch_backup: float
    lip: float
    floor: float
    floor_backup: float
    door: float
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
    tip_below: float
    burner_length: float
    burner_head: float
    manifold: float
    stand: float
    corner: Angle
    top_tie: Angle
    bottom_tie: Angle
    floor_perimeter: Angle
    skewback_brace: Angle

    def refuse_shared(self) -> None:
        """What can't be built in any of them: the arch's seat, the ports' and the flues'
        places, the room under the floor."""
        if not 0 < self.rise <= self.width / 2:
            raise ValueError("a sprung arch rises more than nothing and no more than half its span")
        if self.lip <= 0:
            raise ValueError(
                "the arch's first brick must rest on the wall: a skewback that starts at the "
                "wall's inside edge is Olsen's bad design (p.53, Fig. 2-38)"
            )
        if self.heel[0] >= self.outside_width / 2:
            raise ValueError(
                "the skewback doesn't fit on the wall: a smaller lip or a thicker wall"
            )
        if not self.port_diameter / 2 < self.from_end < self.depth / 2:
            raise ValueError("the end burner ports must open into the chamber")
        if self.flues < 1 or self.flues * self.flue_length >= self.depth:
            raise ValueError("the exit flues don't fit along the crown")
        if self.flue_width >= self.width / 2:
            raise ValueError("an exit flue belongs in the arch's key-brick row (Fig. 6-68)")
        if self.stand <= self.tip_below + self.burner_length + self.manifold:
            raise ValueError(
                "the frame must stand the floor high enough for a burner under its port and "
                "the manifold under the burner"
            )

    @property
    def half(self) -> float:
        return self.width / 2

    @property
    def wall_thickness(self) -> float:
        return self.wall + self.backup

    @property
    def outside_width(self) -> float:
        return self.width + 2 * self.wall_thickness

    @property
    def back(self) -> float:
        """y of the back wall's outside."""
        return self.depth + self.wall_thickness

    @property
    def bottom(self) -> float:
        """z of the floor's underside."""
        return -(self.floor + self.floor_backup)

    @property
    def ground(self) -> float:
        """z of the ground the frame stands on."""
        return self.bottom - self.stand

    @property
    def curve(self) -> Curve:
        """The chamber arch's inside."""
        return Curve(self.width, self.height, self.rise)

    @property
    def arch_thickness(self) -> float:
        return self.arch + self.arch_backup

    @property
    def top(self) -> float:
        """z of the arch's outside at the crown."""
        return self.height + self.rise + self.arch_thickness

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

    @property
    def section_area(self) -> float:
        """The chamber's cross-section: the box to the springing and the segment under the arch."""
        return self.width * self.height + self.curve.segment_area

    @property
    def arch_length(self) -> float:
        """The chamber arch's inside, springing to springing along the curve."""
        return 2 * self.curve.radius * self.curve.half_angle

    @property
    def port_area(self) -> float:
        """All the burner ports together (m²): the inlet."""
        return 2 * self.per_side * math.pi * self.port_diameter**2 / 4

    @property
    def port_pitch(self) -> float:
        """Centre to centre along a side; nothing for a single port."""
        rows = self.port_rows
        return rows[1] - rows[0] if len(rows) > 1 else 0.0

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
    def flue_rows(self) -> tuple[float, ...]:
        """y of each exit flue's centre, evenly along the crown."""
        pitch = self.depth / self.flues
        return tuple((i + 0.5) * pitch for i in range(self.flues))


STEEL = "angle iron"  # Olsen's word (p.174); no grade is printed


TUBE = "steel tube"


def barrel(curve: Curve, beyond: float, y0: float, y1: float) -> bd.Part:
    """A cylinder about an arch's axis, ``beyond`` outside its inside radius, from y0 to y1."""
    return (
        bd.Pos(0, (y0 + y1) / 2 * MM, curve.centre * MM)
        * bd.Rot(90, 0, 0)
        * bd.Cylinder((curve.radius + beyond) * MM, (y1 - y0) * MM)
    )


def under_arch(curve: Curve, half: float, top: float, y0: float, y1: float) -> bd.Part:
    """The space under an arch's inside and over its springing line, from y0 to y1."""
    above = box((-half, y0, curve.springing), (half, y1, top))
    return common(barrel(curve, 0.0, y0, y1), above)


def arch_rings(g: UpdraftGeometry) -> tuple[bd.Part, bd.Part]:
    """The arch's hot ring and its backup ring, their feet cut level on the walls, with the
    exit flues cut through both."""
    c, y0, y1 = g.curve, 0.0, g.back
    (tx, tz), reach = g.toe, 2 * (c.radius + g.arch_thickness)
    dx, dz = reach * math.sin(g.skew_angle), reach * math.cos(g.skew_angle)
    between = profile([(tx, tz), (dx, c.centre + dz), (-dx, c.centre + dz), (-tx, tz)], y0, y1)
    bore = barrel(c, 0.0, y0 - 1.0, y1 + 1.0)
    middle = barrel(c, g.arch, y0 - 1.0, y1 + 1.0)
    hot = common(less(barrel(c, g.arch, y0, y1), bore), between)
    cold = common(less(barrel(c, g.arch_thickness, y0, y1), middle), between)
    for y in g.flue_rows:
        flue = box(
            (-g.flue_width / 2, y - g.flue_length / 2, g.height),
            (g.flue_width / 2, y + g.flue_length / 2, g.top + 1.0),
        )
        hot, cold = less(hot, flue), less(cold, flue)
    return hot, cold


def skewback(g: UpdraftGeometry, side: int) -> bd.Part:
    """A skewback: level on the wall, flush with its outside, its sloping face to the arch."""
    (tx, tz), (hx, hz) = g.toe, g.heel
    out = g.outside_width / 2
    points = [(tx, tz), (hx, hz), (out, hz), (out, tz)]
    return profile([(side * x, z) for x, z in points], 0.0, g.back)


def back_wall(g: UpdraftGeometry) -> tuple[bd.Part, bd.Part]:
    """The back wall's two layers between the side walls, built up under the arch."""
    layers: list[bd.Part] = []
    for y0, y1 in ((g.depth, g.depth + g.wall), (g.depth + g.wall, g.back)):
        wall = box((-g.half, y0, g.bottom), (g.half, y1, g.height))
        layers.append(plus(wall, under_arch(g.curve, g.half, g.top, y0, y1)))
    return layers[0], layers[1]


def bore_ports(
    g: UpdraftGeometry, x: float, hot: bd.Part, cold: bd.Part
) -> tuple[bd.Part, bd.Part]:
    """A floor's two layers with one side's row of burner ports bored straight up at x."""
    for y in g.port_rows:
        bore = bd.Pos(x * MM, y * MM, g.bottom / 2 * MM) * bd.Cylinder(
            g.port_diameter / 2 * MM, -4 * g.bottom * MM
        )
        hot, cold = less(hot, bore), less(cold, bore)
    return hot, cold


def damper_slab(g: UpdraftGeometry) -> bd.Part:
    """The damper slab on the crown, pushed to the right of the flues: open."""
    x0 = g.flue_width / 2
    return box((x0, 0.0, g.top), (x0 + 2 * g.flue_width, g.depth, g.top + g.damper))


def burner_parts(
    g: UpdraftGeometry, port_x: float
) -> tuple[list[tuple[str, bd.Part]], list[tuple[str, bd.Part]]]:
    """A burner standing under each port, drawn as a plain cylinder of its length and head, and
    the manifold tube under each row, drawn solid. ``port_x`` is the right row's x."""
    tip = g.bottom - g.tip_below
    foot = tip - g.burner_length
    burners: list[tuple[str, bd.Part]] = []
    manifolds: list[tuple[str, bd.Part]] = []
    for side, name in ((-1, "left"), (1, "right")):
        x = side * port_x
        for i, y in enumerate(g.port_rows, start=1):
            body = bd.Pos(x * MM, y * MM, (tip + foot) / 2 * MM) * bd.Cylinder(
                g.burner_head / 2 * MM, g.burner_length * MM
            )
            burners.append((f"{name} burner {i}", body))
        half = g.manifold / 2
        tube = box(
            (x - half, g.port_rows[0] - g.manifold, foot - g.manifold),
            (x + half, g.port_rows[-1] + g.manifold, foot),
        )
        manifolds.append((f"{name} manifold", tube))
    return burners, manifolds
