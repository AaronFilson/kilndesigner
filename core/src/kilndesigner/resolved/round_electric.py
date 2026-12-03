"""A faceted electric top-loader's geometry, and its solid, brick by brick.

The ring is a regular polygon of whole bricks, one to a side in each course, the brick's full
face on the outside and its ends cut to the mitre (the owner, 2026-10-30;
docs/research/electric-kiln-survey.md, which checks the rule against six published kilns). The
frame: the chamber's axis is z, the floor slab's top is z = 0, and the front (the peepholes'
side) faces −y. Lengths here are metres; the solids are built in millimetres, as CAD files are.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property

import build123d as bd

from kilndesigner.resolved.elements import coil
from kilndesigner.resolved.model import RoundElectricKiln

MM = 1000.0  # millimetres in a metre


@dataclass(frozen=True)
class Geometry:
    """The kiln's sizes, all worked from the model's values (m)."""

    sides: int
    face: float
    wall: float
    course: float
    courses: int
    floor: float
    lid: float
    stand: float
    peep_count: int
    peep_diameter: float
    peep_height: float  # the hole's centre above its course's bed
    groove: float  # the element groove's width, and its depth
    grooves_per_course: int

    @staticmethod
    def of(kiln: RoundElectricKiln) -> Geometry:
        c = kiln.chamber
        depth, course = c.depth.metres(), c.course.metres()
        courses = round(depth / course)
        if courses < 1 or abs(courses * course - depth) > 1e-6:
            raise ValueError(
                f"the chamber's depth ({c.depth.value}) isn't a whole number of courses "
                f"({c.course.value}): the walls are whole bricks"
            )
        sides = c.sides.count()
        if sides < 3:
            raise ValueError("a ring needs at least three sides")
        peeps = kiln.peepholes.count.count()
        if peeps < 0 or (peeps and courses % peeps):
            raise ValueError(
                f"{peeps} peepholes don't divide {courses} courses evenly: say where they are"
            )
        geometry = Geometry(
            sides=sides,
            face=c.brick_face.metres(),
            wall=c.wall.metres(),
            course=course,
            courses=courses,
            floor=kiln.floor.thickness.metres(),
            lid=kiln.lid.thickness.metres(),
            stand=kiln.stand.height.metres(),
            peep_count=peeps,
            peep_diameter=kiln.peepholes.diameter.metres(),
            peep_height=kiln.peepholes.height_in_course.metres(),
            groove=coil(kiln).groove,
            grooves_per_course=kiln.grooves.per_course.count(),
        )
        if geometry.inner_apothem <= 0:
            raise ValueError("the wall is thicker than the ring is wide: no chamber is left")
        if geometry.grooves_per_course < 1:
            raise ValueError("each course needs at least one element groove")
        hole = (
            geometry.peep_height - geometry.peep_diameter / 2,
            geometry.peep_height + geometry.peep_diameter / 2,
        )
        if hole[0] <= 0 or hole[1] >= course:
            raise ValueError("a peephole must fit within one course")
        if geometry.groove >= course / geometry.grooves_per_course:
            raise ValueError("the element grooves are wider than their spacing up the wall")
        if geometry.groove >= geometry.wall:
            raise ValueError("the element groove is as deep as the wall is thick")
        for height in geometry.groove_heights:
            low, high = height - geometry.groove / 2, height + geometry.groove / 2
            if peeps and hole[0] < high and low < hole[1]:
                raise ValueError("a peephole runs into an element groove in its course")
        return geometry

    @property
    def half_angle(self) -> float:
        return math.pi / self.sides

    @property
    def outer_apothem(self) -> float:
        """Centre to the middle of an outside face: half a brick's face over tan(π/N)."""
        return self.face / (2 * math.tan(self.half_angle))

    @property
    def inner_apothem(self) -> float:
        return self.outer_apothem - self.wall

    @property
    def depth(self) -> float:
        return self.courses * self.course

    @property
    def height(self) -> float:
        """The body, from the floor slab's underside to the lid's top."""
        return self.floor + self.depth + self.lid

    def across_flats(self, apothem: float) -> float:
        return 2 * apothem

    def across_corners(self, apothem: float) -> float:
        return 2 * apothem / math.cos(self.half_angle)

    @property
    def opening(self) -> float:
        """The inside 'diameter' as makers print it: the mean of flats and corners."""
        a = self.inner_apothem
        return 0.5 * (self.across_flats(a) + self.across_corners(a))

    def plan_area(self, apothem: float) -> float:
        return self.sides * apothem**2 * math.tan(self.half_angle)

    def perimeter(self, apothem: float) -> float:
        return 2 * self.sides * apothem * math.tan(self.half_angle)

    @property
    def chamber_volume(self) -> float:
        return self.plan_area(self.inner_apothem) * self.depth

    @property
    def wall_bricks(self) -> int:
        return self.sides * self.courses

    @property
    def peep_courses(self) -> tuple[int, ...]:
        """The courses (0 is the lowest) a peephole is bored through: the upper of each group."""
        if not self.peep_count:
            return ()
        group = self.courses // self.peep_count
        return tuple((i + 1) * group - 1 for i in range(self.peep_count))

    @property
    def peep_levels(self) -> tuple[float, ...]:
        """Each peephole's centre above the floor."""
        return tuple(c * self.course + self.peep_height for c in self.peep_courses)

    @property
    def groove_spacing(self) -> float:
        """Centre to centre up the wall: the grooves share each course evenly."""
        return self.course / self.grooves_per_course

    @property
    def groove_heights(self) -> tuple[float, ...]:
        """Each groove's centre above its course's bed."""
        return tuple((i + 0.5) * self.groove_spacing for i in range(self.grooves_per_course))

    @property
    def groove_levels(self) -> tuple[float, ...]:
        """Each element groove's centre above the floor."""
        return tuple(c * self.course + h for c in range(self.courses) for h in self.groove_heights)

    @property
    def groove_volume(self) -> float:
        """The space the grooves add to the chamber (m³)."""
        ring = self.plan_area(self.inner_apothem + self.groove) - self.plan_area(self.inner_apothem)
        return ring * self.groove * len(self.groove_levels)


@dataclass(frozen=True)
class KilnPart:
    """One piece of the kiln as built: a brick or a slab."""

    name: str
    kind: str  # wall-brick, peep-brick, floor, lid
    material: str
    solid: bd.Part


@dataclass(frozen=True)
class KilnSolid:
    geometry: Geometry
    parts: tuple[KilnPart, ...]

    @cached_property
    def compound(self) -> bd.Compound:
        return bd.Compound(children=[p.solid for p in self.parts], label="kiln")

    def volume(self, kind: str | None = None) -> float:
        """The solid volume of the parts of a kind, or of all (m³)."""
        return sum(p.solid.volume for p in self.parts if kind in (None, p.kind)) / MM**3

    def count(self, *kinds: str) -> int:
        return sum(1 for p in self.parts if p.kind in kinds)


def _prism(points: list[tuple[float, float]], z: float, height: float) -> bd.Part:
    """A plan polygon (m) raised from ``z`` by ``height``, as a solid in mm."""
    face = bd.make_face(bd.Polyline(*[(x * MM, y * MM) for x, y in points], close=True))
    return bd.Pos(0, 0, z * MM) * bd.extrude(face, amount=height * MM)


def _ring(g: Geometry, apothem: float) -> list[tuple[float, float]]:
    """The corners of the regular polygon of this apothem, a flat facing −y."""
    r = apothem / math.cos(g.half_angle)
    start = -math.pi / 2 - g.half_angle
    return [
        (r * math.cos(start + 2 * g.half_angle * k), r * math.sin(start + 2 * g.half_angle * k))
        for k in range(g.sides)
    ]


def _brick_plan(g: Geometry, facet: int) -> list[tuple[float, float]]:
    """One mitred brick in plan: its whole face outside, its ends cut on the corners' rays."""
    theta = -math.pi / 2 + 2 * g.half_angle * facet
    radial = (math.cos(theta), math.sin(theta))
    along = (-math.sin(theta), math.cos(theta))
    half_out = g.face / 2
    half_in = g.inner_apothem * math.tan(g.half_angle)
    corners = [
        (g.outer_apothem, -half_out),
        (g.outer_apothem, half_out),
        (g.inner_apothem, half_in),
        (g.inner_apothem, -half_in),
    ]
    return [(radial[0] * v + along[0] * u, radial[1] * v + along[1] * u) for v, u in corners]


def _groove_plan(g: Geometry, facet: int) -> list[tuple[float, float]]:
    """The groove's cut across one brick in plan: from inside the face to the groove's depth,
    wider than the brick, so the cut runs out through both mitres."""
    theta = -math.pi / 2 + 2 * g.half_angle * facet
    radial = (math.cos(theta), math.sin(theta))
    along = (-math.sin(theta), math.cos(theta))
    near, far = g.inner_apothem - g.wall, g.inner_apothem + g.groove
    corners = [(far, -g.face), (far, g.face), (near, g.face), (near, -g.face)]
    return [(radial[0] * v + along[0] * u, radial[1] * v + along[1] * u) for v, u in corners]


def _less(solid: bd.Part, cutter: bd.Part) -> bd.Part:
    out = solid - cutter
    assert isinstance(out, bd.Part)
    return out


def build(kiln: RoundElectricKiln) -> KilnSolid:
    """The kiln's solid: the floor slab, every wall brick in its course, and the lid."""
    g = Geometry.of(kiln)
    outline = _ring(g, g.outer_apothem)
    parts = [
        KilnPart(
            "floor slab", "floor", kiln.floor.material.text(), _prism(outline, -g.floor, g.floor)
        )
    ]
    wall_material = kiln.chamber.material.text()
    for course in range(g.courses):
        for facet in range(g.sides):
            solid = _prism(_brick_plan(g, facet), course * g.course, g.course)
            for height in g.groove_heights:
                slot = _prism(
                    _groove_plan(g, facet),
                    course * g.course + height - g.groove / 2,
                    g.groove,
                )
                solid = _less(solid, slot)
            kind = "wall-brick"
            if facet == 0 and course in g.peep_courses:
                level = g.peep_levels[g.peep_courses.index(course)]
                bore = (
                    bd.Pos(0, -(g.inner_apothem + g.wall / 2) * MM, level * MM)
                    * bd.Rot(90, 0, 0)
                    * bd.Cylinder(g.peep_diameter / 2 * MM, 2 * g.wall * MM)
                )
                solid = _less(solid, bore)
                kind = "peep-brick"
            parts.append(
                KilnPart(f"course {course + 1}, brick {facet + 1}", kind, wall_material, solid)
            )
    parts.append(KilnPart("lid", "lid", kiln.lid.material.text(), _prism(outline, g.depth, g.lid)))
    return KilnSolid(g, tuple(parts))
