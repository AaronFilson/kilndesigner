"""A box gas kiln: a sprung arch on skewbacks, a hung door, floor flues and a chimney behind.

The model, its geometry and its solid, after Olsen's drawings of the Kähler salt kiln (The Kiln
Book, 4th ed., p.136, Figs 5-17 to 5-19) and his chapter on construction (p.53, skewbacks).

**The body.** Two side walls, a back wall and one sprung arch that spans the width from the
chamber's front to the back wall's outside. Over the arch and its skewbacks the top is filled
level, a little over the crown, so the body is square outside (Fig. 5-17's outline, and the
photograph, Fig. 5-21).

**The front** (the photographs, Figs 5-20 and 5-21). The door surround is one flat slab across
the whole front, as thick as the reveal, from the floor slab's underside to the body's square
top, with the chamber's own section cut through it: straight sides and the arch's curve over.
The door closes on its flat face. The door is a flat rectangle hung outside: it laps the opening
at each side and below, and over the crown by less, so its flat top stands below the body's top
and the surround shows all round it.

**The arch** sits on skewbacks, and the skewbacks sit level on the walls (p.53). The arch's
inside springs from the walls' inside top edges, but the skewback's sloping face starts a lip's
width back from that edge, so the arch's first brick rests on the wall itself (Fig. 2-36). An
arch whose skewback starts at the wall's edge is Olsen's "bad design" (Fig. 2-38). The back wall
is built up under the arch to close its end.

**The gases' way out** (Figs 5-18, 5-19). The floor slab stops short of the front, leaving a
slot across the chamber. Under the slab, channels between brick webs run from the slot to the
back, pass under the back wall into a collecting channel, and rise in a chimney built against
the back wall, with a damper through the chimney's back.

**Ports.** Round burner ports in dense port blocks let into the side walls: the left wall's near
the front, the right wall's near the back, so the flames turn the same way round the setting.
Two salt ports slope down through the arch's right haunch, front and back. Spy and draw
holes pass through the door, and spy holes through the right wall near the front, facing the
left wall's burners (Fig. 5-18 labels both).

The frame: x runs across the width (the kiln's right is +x), y from the chamber's front (0) to
the back, z up from the floor slab's top. Lengths here are metres.

Not modelled: the steel frame that holds the arch's thrust and carries the door, the door's
hinges and clamps, the burners themselves, and mortar joints.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import build123d as bd

from kilndesigner.resolved import laid
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.plumbing import PlumbingConfig, PlumbingTopology, plumbing_parts
from kilndesigner.resolved.solid import MM, KilnPart, Solid, box, common, less, plus, profile
from kilndesigner.resolved.steel import (
    Member,
    Steel,
    TieRod,
    angle,
    default_valve_spring,
    tie_rod_spec,
)


class BoxChamber(Strict):
    width: Value
    depth: Value  # the front of the chamber (behind the reveal) to the back wall
    height: Value  # the floor to the arch's springing line
    wall: Value
    reveal: Value  # how far the body runs forward of the chamber, to the door's face
    material: Value


class Arch(Strict):
    rise: Value
    thickness: Value
    lip: Value  # the skewback's sloping face starts this far back from the wall's inside edge
    material: Value
    cover: Value  # the level fill over the arch: its thickness over the crown
    fill_material: Value


class Hearth(Strict):
    """The floor: a slab that stops short of the front, over channels between brick webs."""

    slab: Value
    gap: Value  # the slot between the chamber's front and the slab
    flues: Value
    flue_width: Value
    flue_height: Value
    web: Value  # the brick between two channels
    base: Value  # the thickness under the channels
    material: Value


class Door(Strict):
    thickness: Value
    lap: Value  # how far the door reaches past the opening, each side and below the floor
    top_lap: Value  # how far its flat top stands over the opening's crown
    material: Value


class Setting(Strict):
    """The stacking space's plan, in the chamber's middle; it runs from the floor to the arch
    line."""

    width: Value
    depth: Value


class Burners(Strict):
    fuel: Value
    model: Value  # a forced-air burner with a published rating (data/gas.yaml), one to a port
    firing_rate: Value  # the heat put in at full fire, for each cubic foot of chamber
    air_ratio: Value
    port_diameter: Value
    block: Value  # a port block's square face; it is as thick as the wall
    block_material: Value
    from_end: Value  # a port's centre from the end of the chamber it is nearest
    left: list[Value]  # each port's height above the floor; the left wall's are near the front
    right: list[Value]  # the right wall's are near the back


class SaltPorts(Strict):
    """Two round ports sloping down through the arch's right haunch, front and back."""

    diameter: Value
    from_end: Value  # a port's centre from the end of the chamber it is nearest
    inset: Value  # where a port meets the arch's inside, in from the right wall's face
    slope: Value  # degrees above level, rising outward


class Chimney(Strict):
    """A brick stack against the back wall, over the collecting channel."""

    width: Value  # the flue, across the kiln
    depth: Value  # the flue, front to back
    wall: Value
    height: Value  # the chimney's top above the chamber's floor
    damper_height: Value  # the damper's underside above the floor
    damper_thickness: Value
    material: Value


class SpyHoles(Strict):
    """Spy and draw holes through the door, and spy holes through the right wall near the front,
    facing the left wall's burners (Fig. 5-18 labels both)."""

    diameter: Value
    heights: list[Value]
    wall_diameter: Value
    wall_from_front: Value  # a wall spy hole's centre behind the chamber's front
    wall_heights: list[Value]


class BrickShell(Strict):
    brick_emissivity: Value


class BoxPrinted(Strict):
    """What the source prints of the finished kiln: checks, never inputs."""

    outside_width: Value | None = None
    stacking: Value | None = None
    door_to_back: Value | None = None


class BoxGasFrame(Strict):
    """Buckstay angle-iron frame and overhead spring-loaded tie rods for a box gas kiln."""

    corner: Value
    top_tie: Value
    bottom_tie: Value
    skewback_brace: Value
    tie_rod: Value | None = None
    spring: Value | None = None


class BoxGasKiln(Resolved):
    kind: Literal["box-gas"]
    chamber: BoxChamber
    arch: Arch
    hearth: Hearth
    door: Door
    setting: Setting
    burners: Burners
    salt_ports: SaltPorts
    chimney: Chimney
    spy_holes: SpyHoles
    shell: BrickShell
    load: Load
    site: Site
    rating: Rating
    frame: BoxGasFrame | None = None
    plumbing: PlumbingConfig | None = None
    printed: BoxPrinted = BoxPrinted()


@dataclass(frozen=True)
class Port:
    """A burner port's centre: which wall, how far behind the chamber's front, how high (m)."""

    wall: Literal["left", "right"]
    y: float
    z: float


@dataclass(frozen=True)
class BoxGeometry:
    """The kiln's sizes, all worked from the model's values (m; the slope in radians)."""

    width: float
    depth: float
    height: float
    wall: float
    reveal: float
    rise: float
    arch: float
    lip: float
    cover: float
    slab: float
    gap: float
    flues: int
    flue_width: float
    flue_height: float
    web: float
    base: float
    door: float
    lap: float
    top_lap: float
    setting_width: float
    setting_depth: float
    port_diameter: float
    block: float
    ports: tuple[Port, ...]
    salt_diameter: float
    salt_from_end: float
    salt_inset: float
    salt_slope: float
    chimney_width: float
    chimney_depth: float
    chimney_wall: float
    chimney_height: float
    damper_height: float
    damper_thickness: float
    spy_diameter: float
    spy_heights: tuple[float, ...]
    wall_spy_diameter: float
    wall_spy_y: float
    wall_spy_heights: tuple[float, ...]

    @staticmethod
    def of(kiln: BoxGasKiln) -> BoxGeometry:
        c, a, h, b = kiln.chamber, kiln.arch, kiln.hearth, kiln.burners
        s, ch = kiln.salt_ports, kiln.chimney
        depth = c.depth.metres()
        from_end = b.from_end.metres()
        ports = tuple(Port("left", from_end, v.metres()) for v in b.left) + tuple(
            Port("right", depth - from_end, v.metres()) for v in b.right
        )
        g = BoxGeometry(
            width=c.width.metres(),
            depth=depth,
            height=c.height.metres(),
            wall=c.wall.metres(),
            reveal=c.reveal.metres(),
            rise=a.rise.metres(),
            arch=a.thickness.metres(),
            lip=a.lip.metres(),
            cover=a.cover.metres(),
            slab=h.slab.metres(),
            gap=h.gap.metres(),
            flues=h.flues.count(),
            flue_width=h.flue_width.metres(),
            flue_height=h.flue_height.metres(),
            web=h.web.metres(),
            base=h.base.metres(),
            door=kiln.door.thickness.metres(),
            lap=kiln.door.lap.metres(),
            top_lap=kiln.door.top_lap.metres(),
            setting_width=kiln.setting.width.metres(),
            setting_depth=kiln.setting.depth.metres(),
            port_diameter=b.port_diameter.metres(),
            block=b.block.metres(),
            ports=ports,
            salt_diameter=s.diameter.metres(),
            salt_from_end=s.from_end.metres(),
            salt_inset=s.inset.metres(),
            salt_slope=math.radians(s.slope.number()),
            chimney_width=ch.width.metres(),
            chimney_depth=ch.depth.metres(),
            chimney_wall=ch.wall.metres(),
            chimney_height=ch.height.metres(),
            damper_height=ch.damper_height.metres(),
            damper_thickness=ch.damper_thickness.metres(),
            spy_diameter=kiln.spy_holes.diameter.metres(),
            spy_heights=tuple(v.metres() for v in kiln.spy_holes.heights),
            wall_spy_diameter=kiln.spy_holes.wall_diameter.metres(),
            wall_spy_y=kiln.spy_holes.wall_from_front.metres(),
            wall_spy_heights=tuple(v.metres() for v in kiln.spy_holes.wall_heights),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        """Say why, rather than build a kiln that can't stand or can't be fired."""
        if not 0 < self.rise <= self.width / 2:
            raise ValueError("a sprung arch rises more than nothing and no more than half its span")
        if self.lip <= 0:
            raise ValueError(
                "the arch's first brick must rest on the wall: a skewback that starts at the "
                "wall's inside edge is Olsen's bad design (p.53, Fig. 2-38)"
            )
        toe = self.radius * math.cos(self.half_angle) / math.cos(self.skew_angle)
        if toe >= self.radius + self.arch or self.heel[0] >= self.outside_width / 2:
            raise ValueError(
                "the skewback doesn't fit on the wall: a smaller lip or a thicker wall"
            )
        if self.cover < 0:
            raise ValueError("the fill over the arch can't be thinner than nothing")
        if not 0 < self.lap <= self.wall:
            raise ValueError(
                "the door must lap the opening and be no wider than its surround, the walls' "
                "outside"
            )
        if self.top_lap <= 0 or self.door_top > self.top:
            raise ValueError(
                "the door's flat top must stand over the opening's crown and no higher than the "
                "kiln's top"
            )
        if not 0 < self.gap < self.depth:
            raise ValueError("the floor slab's slot leaves no slab")
        if self.flues < 1 or self.channel_span > self.width + self.wall:
            raise ValueError("the floor's channels run too far under the side walls")
        if self.setting_width > self.width or self.setting_depth > self.depth:
            raise ValueError("the setting is bigger than the chamber")
        reach = max(self.block, self.port_diameter) / 2
        for port in self.ports:
            if port.z - reach <= 0 or port.z + reach >= self.height:
                raise ValueError(
                    "a burner port's block must lie between the floor and the arch line"
                )
            if port.y - reach < 0 or port.y + reach > self.depth:
                raise ValueError("a burner port's block runs past the end of its wall")
        if self.block < self.port_diameter:
            raise ValueError("a port block is smaller than its port")
        for z in self.spy_heights:
            if z - self.spy_diameter / 2 <= 0 or z + self.spy_diameter / 2 >= self.height:
                raise ValueError("a spy hole must lie between the floor and the arch line")
        r = self.wall_spy_diameter / 2
        if not r < self.wall_spy_y < self.depth - r:
            raise ValueError("a wall spy hole must open into the chamber, behind its front")
        for z in self.wall_spy_heights:
            if z - r <= 0 or z + r >= self.height:
                raise ValueError("a wall spy hole must lie between the floor and the arch line")
            for port in self.ports:
                if (
                    port.wall == "right"
                    and abs(port.y - self.wall_spy_y) < reach + r
                    and abs(port.z - z) < reach + r
                ):
                    raise ValueError("a wall spy hole runs into a burner port's block")
        if not 0 < self.salt_inset < self.width / 2:
            raise ValueError("a salt port must meet the arch's inside, between wall and crown")
        if self.chimney_height <= self.top:
            raise ValueError("the chimney's top is no higher than the arch")
        if self.chimney_width + 2 * self.chimney_wall > self.outside_width:
            raise ValueError("the chimney is wider than the kiln")

    # --- the outline ---------------------------------------------------------------------------

    @property
    def half(self) -> float:
        return self.width / 2

    @property
    def outside_width(self) -> float:
        return self.width + 2 * self.wall

    @property
    def face(self) -> float:
        """y of the face the door closes on: the body's front."""
        return -self.reveal

    @property
    def front(self) -> float:
        """y of the door's outside face."""
        return -self.reveal - self.door

    @property
    def back(self) -> float:
        """y of the back wall's outside face, which the chimney is built against."""
        return self.depth + self.wall

    @property
    def chimney_back(self) -> float:
        """y of the chimney's outside face."""
        return self.back + self.chimney_depth + self.chimney_wall

    @property
    def body_length(self) -> float:
        """The body, from the door's face to the back wall's outside."""
        return self.back - self.face

    @property
    def door_to_back(self) -> float:
        """The door's inside face to the back wall's."""
        return self.reveal + self.depth

    @property
    def bottom(self) -> float:
        """z of the base's underside."""
        return -(self.slab + self.flue_height + self.base)

    # --- the arch ------------------------------------------------------------------------------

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
    def skew_angle(self) -> float:
        """The angle from the crown to a skewback's sloping face, at the arch's centre: the
        radial plane through the point on the wall's top a lip back from its inside edge."""
        return math.atan((self.half + self.lip) / (self.radius * math.cos(self.half_angle)))

    @property
    def toe(self) -> tuple[float, float]:
        """(x, z) where the right skewback's sloping face meets the wall's top."""
        return self.half + self.lip, self.height

    @property
    def heel(self) -> tuple[float, float]:
        """(x, z) where the right skewback's sloping face meets the arch's outside."""
        r = self.radius + self.arch
        return r * math.sin(self.skew_angle), self.arch_centre + r * math.cos(self.skew_angle)

    @property
    def crown(self) -> float:
        """z of the arch's outside at the crown."""
        return self.height + self.rise + self.arch

    @property
    def top(self) -> float:
        """z of the body's square top: the fill's level surface, over the crown by the cover."""
        return self.crown + self.cover

    @property
    def door_top(self) -> float:
        """z of the door's flat top."""
        return self.height + self.rise + self.top_lap

    @property
    def fill_area(self) -> float:
        """The fill's section (m²): the rectangle from the skewbacks' tops to the body's top,
        less the arch's outside above the skewbacks' heels."""
        r, t = self.radius + self.arch, self.skew_angle
        return self.outside_width * (self.top - self.heel[1]) - r**2 * (
            t - math.sin(t) * math.cos(t)
        )

    @property
    def segment_area(self) -> float:
        """The area between the arch line and the arch's inside (m²)."""
        r, t = self.radius, self.half_angle
        return r**2 * (t - math.sin(t) * math.cos(t))

    @property
    def arch_length(self) -> float:
        """The arch's inside, round the curve from springing to springing."""
        return 2 * self.radius * self.half_angle

    def inside(self, x: float) -> float:
        """z of the arch's inside above a point x from the centre line."""
        return self.arch_centre + math.sqrt(self.radius**2 - x**2)

    # --- the spaces ----------------------------------------------------------------------------

    @property
    def chamber_volume(self) -> float:
        """The space the burners heat: the door's face to the back wall, floor to arch."""
        return (self.width * self.height + self.segment_area) * self.door_to_back

    @property
    def setting_volume(self) -> float:
        return self.setting_width * self.setting_depth * self.height

    @property
    def channel_span(self) -> float:
        """The channels and the webs between them, across the kiln."""
        return self.flues * self.flue_width + (self.flues - 1) * self.web

    @property
    def flue_centres(self) -> tuple[float, ...]:
        """x of each channel under the floor."""
        first = -self.channel_span / 2 + self.flue_width / 2
        return tuple(first + i * (self.flue_width + self.web) for i in range(self.flues))

    @property
    def salt_ports(self) -> tuple[tuple[float, float, float], ...]:
        """(x, y, z) where each salt port's axis meets the arch's inside."""
        x = self.half - self.salt_inset
        return tuple(
            (x, y, self.inside(x)) for y in (self.salt_from_end, self.depth - self.salt_from_end)
        )


BoxSolid = Solid[BoxGeometry]
"""Parts' kinds: base, floor, wall, port-block, skewback, arch, fill, surround, door, chimney,
damper."""


def _barrel(g: BoxGeometry, radius: float, y0: float, y1: float) -> bd.Part:
    """A cylinder about the arch's axis, from y0 to y1."""
    return (
        bd.Pos(0, (y0 + y1) / 2 * MM, g.arch_centre * MM)
        * bd.Rot(90, 0, 0)
        * bd.Cylinder(radius * MM, (y1 - y0) * MM)
    )


def _bore(
    at: tuple[float, float, float], toward: Literal["x", "y"], d: float, long: float
) -> bd.Part:
    """A round hole's cutter, level, centred on a point."""
    turn = bd.Rot(0, 90, 0) if toward == "x" else bd.Rot(90, 0, 0)
    return bd.Pos(at[0] * MM, at[1] * MM, at[2] * MM) * turn * bd.Cylinder(d / 2 * MM, long * MM)


def _arch(g: BoxGeometry) -> bd.Part:
    """The arch: the ring between its inside and outside radii, from one skewback's sloping
    face to the other's, its feet cut level where they rest on the walls."""
    y0, y1 = 0.0, g.back
    ring = less(_barrel(g, g.radius + g.arch, y0, y1), _barrel(g, g.radius, y0 - 1.0, y1 + 1.0))
    reach = 2 * (g.radius + g.arch)
    dx, dz = reach * math.sin(g.skew_angle), reach * math.cos(g.skew_angle)
    (tx, tz), zc = g.toe, g.arch_centre
    between = profile([(tx, tz), (dx, zc + dz), (-dx, zc + dz), (-tx, tz)], y0, y1)
    return common(ring, between)


def _skewback(g: BoxGeometry, side: int) -> bd.Part:
    """A skewback: level on the wall, flush with its outside, its sloping face to the arch."""
    (tx, tz), (hx, hz) = g.toe, g.heel
    out = g.outside_width / 2
    points = [(tx, tz), (hx, hz), (out, hz), (out, tz)]
    return profile([(side * x, z) for x, z in points], 0.0, g.back)


def _fill(g: BoxGeometry) -> bd.Part:
    """The level fill over the arch and its skewbacks, which squares the body's top."""
    out = g.outside_width / 2
    block = box((-out, 0.0, g.heel[1]), (out, g.back, g.top))
    return less(block, _barrel(g, g.radius + g.arch, -1.0, g.back + 1.0))


def _surround(g: BoxGeometry, material: str) -> list[KilnPart]:
    """The door surround: coursed masonry across the front, the chamber's section cut through."""
    out = g.outside_width / 2
    opening = box((-g.half, g.face - 1.0, -g.slab), (g.half, 1.0, g.height))
    above = box((-g.half, g.face - 1.0, g.height), (g.half, 1.0, g.crown))
    arch_open = common(_barrel(g, g.radius, g.face - 1.0, 1.0), above)
    return laid.coursed_wall_parts(
        "door surround",
        "surround",
        material,
        (-out, g.face, -g.slab),
        (out, 0.0, g.top),
        "x",
        cutters=[opening, arch_open],
    )


def _side_wall(g: BoxGeometry, side: int, material: str) -> tuple[list[KilnPart], list[bd.Part]]:
    """A side wall laid course by course and the port blocks let into it."""
    name = "left" if side < 0 else "right"
    x0, x1 = sorted((side * g.half, side * g.outside_width / 2))
    cutters: list[bd.Part] = []
    blocks: list[bd.Part] = []
    for port in (p for p in g.ports if p.wall == name):
        r = g.block / 2
        block = box((x0, port.y - r, port.z - r), (x1, port.y + r, port.z + r))
        cutters.append(block)
        hole = _bore(((x0 + x1) / 2, port.y, port.z), "x", g.port_diameter, 2 * g.wall)
        blocks.append(less(block, hole))
    if side > 0:
        for z in g.wall_spy_heights:
            cutters.append(
                _bore(((x0 + x1) / 2, g.wall_spy_y, z), "x", g.wall_spy_diameter, 2 * g.wall)
            )
    bricks = laid.coursed_wall_parts(
        f"{name} wall",
        "wall",
        material,
        (x0, 0.0, -g.slab),
        (x1, g.depth, g.height),
        "y",
        cutters=cutters,
    )
    return bricks, blocks


def _back_wall(g: BoxGeometry, material: str) -> list[KilnPart]:
    """The back wall laid course by course, built up under the arch to close its end."""
    out = g.outside_width / 2
    lower = laid.coursed_wall_parts(
        "back wall", "wall", material, (-out, g.depth, -g.slab), (out, g.back, g.height), "x"
    )
    above = box((-g.half, g.depth, g.height), (g.half, g.back, g.crown))
    gable_mask = common(_barrel(g, g.radius, g.depth, g.back), above)
    upper = laid.coursed_wall_parts(
        "back gable",
        "wall",
        material,
        (-g.half, g.depth, g.height),
        (g.half, g.back, g.crown),
        "x",
        mask=gable_mask,
        stagger=1,
    )
    return [*lower, *upper]


def _base(g: BoxGeometry) -> bd.Part:
    """The base under the kiln and its chimney, with the channels and the collecting channel
    cut in its top, and the sill at the front brought up to the floor."""
    out = g.outside_width / 2
    under = -g.slab - g.flue_height
    base = box((-out, g.face, g.bottom), (out, g.chimney_back, -g.slab))
    for x in g.flue_centres:
        channel = box((x - g.flue_width / 2, 0.0, under), (x + g.flue_width / 2, g.back, -g.slab))
        base = less(base, channel)
    span = g.channel_span / 2
    base = less(base, box((-span, g.back, under), (span, g.back + g.chimney_depth, -g.slab)))
    return plus(base, box((-g.half, g.face, -g.slab), (g.half, 0.0, 0.0)))


def _chimney(g: BoxGeometry, material: str) -> list[KilnPart]:
    """The chimney laid course by course: cover over collecting channel, stack, and upper front."""
    out = g.outside_width / 2
    flue, side = g.chimney_width / 2, g.chimney_width / 2 + g.chimney_wall
    flue_cutter = box((-flue, g.back, -g.slab), (flue, g.back + g.chimney_depth, g.chimney_height))
    reach = flue + g.chimney_wall / 2
    slot_cutter = box(
        (-reach, g.back, g.damper_height),
        (reach, g.chimney_back, g.damper_height + g.damper_thickness),
    )
    return [
        *laid.coursed_wall_parts(
            "chimney cover",
            "chimney",
            material,
            (-out, g.back, -g.slab),
            (out, g.chimney_back, 0.0),
            "x",
            cutters=[flue_cutter],
        ),
        *laid.coursed_wall_parts(
            "chimney stack",
            "chimney",
            material,
            (-side, g.back, 0.0),
            (side, g.chimney_back, g.chimney_height),
            "x",
            cutters=[flue_cutter, slot_cutter],
        ),
        *laid.coursed_wall_parts(
            "chimney front",
            "chimney",
            material,
            (-side, g.back - g.chimney_wall, g.top),
            (side, g.back, g.chimney_height),
            "x",
            cutters=[flue_cutter, slot_cutter],
        ),
    ]


def _damper(g: BoxGeometry) -> bd.Part:
    """The damper, drawn out so the flue is wide open."""
    reach = g.chimney_width / 2 + g.chimney_wall / 2
    y0 = g.back + g.chimney_depth
    return box(
        (-reach, y0, g.damper_height),
        (reach, y0 + g.chimney_depth + 2 * g.chimney_wall, g.damper_height + g.damper_thickness),
    )


def _door(g: BoxGeometry, material: str) -> list[KilnPart]:
    half = g.half + g.lap
    spies = [
        _bore((0.0, (g.front + g.face) / 2, z), "y", g.spy_diameter, 2 * g.door)
        for z in g.spy_heights
    ]
    return laid.coursed_wall_parts(
        "door",
        "door",
        material,
        (-half, g.front, -g.lap),
        (half, g.face, g.door_top),
        "x",
        cutters=spies,
    )


def _salt_cutters(g: BoxGeometry) -> list[bd.Part]:
    """Each salt port's hole: through the arch's right haunch, sloping down into the chamber."""
    long = 4 * (g.arch + g.wall)
    lean = 90.0 - math.degrees(g.salt_slope)
    return [
        bd.Pos(x * MM, y * MM, z * MM)
        * bd.Rot(0, lean, 0)
        * bd.Cylinder(g.salt_diameter / 2 * MM, long * MM)
        for x, y, z in g.salt_ports
    ]


def build(kiln: BoxGasKiln) -> BoxSolid:
    """The kiln's solid, part by part."""
    g = BoxGeometry.of(kiln)
    brick = kiln.chamber.material.text()
    hearth = kiln.hearth.material.text()
    arch_brick = kiln.arch.material.text()
    stack = kiln.chimney.material.text()

    cutters = _salt_cutters(g)
    arch_parts = laid.radial_arch_parts(
        "arch",
        "arch",
        arch_brick,
        _arch(g),
        g.arch_centre,
        g.skew_angle,
        g.radius + g.arch,
        0.0,
        g.back,
        cutters=cutters,
    )
    top_fill = _fill(g)
    skews = {"left": _skewback(g, -1), "right": _skewback(g, 1)}
    for cutter in cutters:
        top_fill = less(top_fill, cutter)
        skews["right"] = less(skews["right"], cutter)

    parts = [
        KilnPart("base", "base", hearth, _base(g)),
        KilnPart(
            "floor slab", "floor", hearth, box((-g.half, g.gap, -g.slab), (g.half, g.depth, 0.0))
        ),
    ]
    for side, name in ((-1, "left"), (1, "right")):
        wall_bricks, blocks = _side_wall(g, side, brick)
        parts += wall_bricks
        parts += [
            KilnPart(
                f"{name} port block {i + 1}", "port-block", kiln.burners.block_material.text(), b
            )
            for i, b in enumerate(blocks)
        ]
    parts += _back_wall(g, brick)
    parts += [
        KilnPart("left skewback", "skewback", brick, skews["left"]),
        KilnPart("right skewback", "skewback", brick, skews["right"]),
    ]
    parts += arch_parts
    parts.append(KilnPart("arch fill", "fill", kiln.arch.fill_material.text(), top_fill))
    parts += _surround(g, brick)
    parts += _door(g, kiln.door.material.text())
    parts += _chimney(g, stack)
    parts.append(KilnPart("damper", "damper", stack, _damper(g)))
    for m in frame_steel(kiln, g):
        parts.append(KilnPart(m.name, "steel", "A36 steel", m.solid))
    if kiln.plumbing is not None:
        x_hdr = -g.outside_width / 2 - 0.18
        z_hdr = max(0.25, g.height * 0.25)
        y_pts = (0.20 * g.body_length, 0.80 * g.body_length)
        topo_s = kiln.plumbing.topology.text()
        topo: PlumbingTopology = (
            topo_s  # type: ignore[assignment]
            if topo_s in ("venturi", "power-burner", "forced-air-pipe", "oil-drip")
            else "power-burner"
        )
        parts += plumbing_parts(
            header_start=(x_hdr, y_pts[0], z_hdr),
            header_axis="y",
            header_length=max(0.25, y_pts[-1] - y_pts[0]),
            burner_anchors=tuple((-g.outside_width / 2, y, z_hdr) for y in y_pts),
            topology=topo,
        )
    return Solid(g, tuple(parts))


def frame_steel(kiln: BoxGasKiln, g: BoxGeometry) -> tuple[Steel, ...]:
    """Angle-iron corner posts, side ties, skewback braces, and spring-loaded overhead tie rods."""
    fr = kiln.frame
    if fr is None:
        return ()
    post = angle(fr.corner.text())
    top_tie = angle(fr.top_tie.text())
    bot_tie = angle(fr.bottom_tie.text())
    skew = angle(fr.skewback_brace.text())
    t = post.thickness
    out = g.outside_width / 2
    y0, y1 = g.face, g.back
    z0, z1 = g.bottom, g.top
    tall = z1 - z0
    members: list[Steel] = [
        Member("front left post", "corner", post, (-out - t, y0 - t, z0), "z", tall, (1, 1)),
        Member("front right post", "corner", post, (out + t, y0 - t, z0), "z", tall, (-1, 1)),
        # Chimney cover sits under z = 0.0 behind y = g.back, so back posts stand from z = 0.0.
        Member("back left post", "corner", post, (-out - t, y1 + t, 0.0), "z", z1, (1, -1)),
        Member("back right post", "corner", post, (out + t, y1 + t, 0.0), "z", z1, (-1, -1)),
    ]
    run_y = (y1 + t - post.leg) - (y0 - t + post.leg)
    y_start = y0 - t + post.leg
    if run_y > 0.05:
        for side_name, sgn in (("left", -1), ("right", 1)):
            members.extend(
                (
                    Member(
                        f"{side_name} top tie",
                        "top tie",
                        top_tie,
                        (sgn * (out + top_tie.thickness), y_start, z1),
                        "y",
                        run_y,
                        (-sgn, 1),
                    ),
                    Member(
                        f"{side_name} bottom tie",
                        "bottom tie",
                        bot_tie,
                        (sgn * out, y_start, z0),
                        "y",
                        run_y,
                        (sgn, 1),
                    ),
                    Member(
                        f"{side_name} skewback brace",
                        "skewback brace",
                        skew,
                        (sgn * out, y_start, g.height),
                        "y",
                        run_y,
                        (sgn, 1),
                    ),
                )
            )
    # Back top ties split on either side of the rear chimney stack
    chimney_outer_x = g.chimney_width / 2 + g.chimney_wall
    back_run = (out + t - post.leg) - chimney_outer_x
    if back_run > 0.02:
        for side_name, x_start in (
            ("back left top tie", -out - t + post.leg),
            ("back right top tie", chimney_outer_x),
        ):
            members.append(
                Member(
                    side_name,
                    "top tie",
                    top_tie,
                    (x_start, y1, z1),
                    "x",
                    back_run,
                    (1, 1),
                )
            )
    # Overhead spring-loaded tie rods resting on top of the side top-tie vertical legs
    if fr.tie_rod is not None:
        rod_spec = tie_rod_spec(fr.tie_rod.text())
        spring = (
            default_valve_spring(fr.spring.text())
            if fr.spring is not None and fr.spring.text() != "none"
            else None
        )
        overhang = spring.free_length + 0.020 if spring is not None else 0.035
        z_rod = z1 + top_tie.leg + rod_spec.diameter / 2
        rod_len = 2 * (out + top_tie.thickness + overhang)
        for idx, y_rod in enumerate((g.depth / 3.0, 2.0 * g.depth / 3.0), start=1):
            members.append(
                TieRod(
                    f"arch tie rod {idx}",
                    "tie rod",
                    rod_spec,
                    (-out - top_tie.thickness - overhang, y_rod, z_rod),
                    "x",
                    rod_len,
                    spring=spring,
                )
            )
    return tuple(members)
