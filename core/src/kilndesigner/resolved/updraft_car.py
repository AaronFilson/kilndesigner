"""An updraft car kiln: a brick box over a car, fired up through the floor, flued at the crown.

The model, its geometry and its solid, after Olsen's photograph of the 50 cu ft car kiln (The
Kiln Book, 4th ed., Fig. 6-61), the owner's reading of it (docs/modeling/olsen-50-car-figures.md)
and Olsen's rules for updraft kilns (pp.170-174). The photograph is of one kiln as built, a
customized example (the owner, 2026-12-05); the kit as Olsen's patent draws its frame is
``updraft_box``. What the maker prints of a kit as sold (its outside, its shelves, its gas, its
shipping weights) is held as checks. The sections, the geometry and the brickwork the two
kilns share are in ``updraft``; what is here is the car kiln's own: its front wall, its door
opening and face arch, the car's deck between two hearths, its door and its frame.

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

**The steel** (Olsen Fig. 6-69, p.174; ``frame_members``). Angle iron: a post up each corner
from the ground to the frame's top, ties between the posts at the ground and at the top, an
angle under the floor's edge and an angle behind each skewback. The frame stands the floor off
the ground, and under each port stands a burner, drawn as a plain cylinder, over a manifold
tube.

Not modelled: the door's own frame, its hinges and locks, the floor joists, the car's
undercarriage and track, the clearance round the car, the hood and stack over the damper, the
flat platform the damper slides on, the gas train, and mortar joints. The steel is laid out,
not sized: no load is carried to it yet.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

import build123d as bd

from kilndesigner.resolved import laid
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.plumbing import PlumbingConfig, PlumbingTopology, plumbing_parts
from kilndesigner.resolved.solid import (
    Curve,
    KilnPart,
    Solid,
    barrel,
    box,
    common,
    less,
    plus,
    profile,
    under_arch,
)
from kilndesigner.resolved.steel import (
    IN,
    Angle,
    IBeam,
    IBeamMember,
    Member,
    Steel,
    TrackRail,
    angle,
    i_beam,
)
from kilndesigner.resolved.updraft import (
    STEEL,
    TUBE,
    ExitFlues,
    Floor,
    FloorBurners,
    KitPrinted,
    UpdraftArch,
    UpdraftChamber,
    UpdraftGeometry,
    UpdraftSetting,
    UpdraftShell,
    arch_ring_parts,
    back_wall_parts,
    bore_ports,
    burner_parts,
    damper_slab,
    shared_sizes,
    skewback,
)


class Opening(Strict):
    """The door opening through the front wall, and the face arch over it."""

    width: Value
    height: Value  # the floor to the face arch's springing line
    rise: Value
    ring: Value  # the face arch's bricks, radially
    skew: Value  # degrees from plumb: the seat cut in each jamb from the opening's top corner
    reveal: Value  # the front wall's thickness: how far the jamb goes in


class CarDoor(Strict):
    thickness: Value
    extension: Value  # the brick carried forward at the right, across the kiln
    below: Value  # how far the door reaches below the floor's top
    material: Value


class CarFrame(Strict):
    """The angle-iron frame (Olsen Fig. 6-69): each member's rolled section by name, and how
    high the frame stands the floor's underside off the ground."""

    corner: Value
    top_tie: Value
    bottom_tie: Value
    floor_perimeter: Value
    skewback_brace: Value
    stand: Value
    car_rails: Value | None = None
    overhead_hoist: Value | None = None


class UpdraftCarKiln(Resolved):
    kind: Literal["updraft-car"]
    chamber: UpdraftChamber
    opening: Opening
    arch: UpdraftArch
    floor: Floor
    door: CarDoor
    setting: UpdraftSetting
    burners: FloorBurners
    flues: ExitFlues
    frame: CarFrame
    shell: UpdraftShell
    load: Load
    site: Site
    rating: Rating
    plumbing: PlumbingConfig | None = None
    printed: KitPrinted = KitPrinted()


@dataclass(frozen=True)
class CarGeometry(UpdraftGeometry):
    """The car kiln's sizes, all worked from the model's values (m): y is 0 at the front
    wall's inside."""

    opening: float
    opening_height: float
    opening_rise: float
    ring: float
    door_skew: float  # radians from plumb
    reveal: float
    extension: float
    below: float
    car_rails: Angle | None = None
    overhead_hoist: IBeam | None = None

    @staticmethod
    def of(kiln: UpdraftCarKiln) -> CarGeometry:
        o, s = kiln.opening, kiln.frame
        shared: dict[str, Any] = dict(
            shared_sizes(
                kiln.chamber, kiln.arch, kiln.floor, kiln.setting, kiln.burners, kiln.flues
            )
        )
        g = CarGeometry(
            **shared,
            opening=o.width.metres(),
            opening_height=o.height.metres(),
            opening_rise=o.rise.metres(),
            ring=o.ring.metres(),
            door_skew=math.radians(o.skew.number()),
            reveal=o.reveal.metres(),
            door=kiln.door.thickness.metres(),
            extension=kiln.door.extension.metres(),
            below=kiln.door.below.metres(),
            stand=s.stand.metres(),
            corner=angle(s.corner.text()),
            top_tie=angle(s.top_tie.text()),
            bottom_tie=angle(s.bottom_tie.text()),
            floor_perimeter=angle(s.floor_perimeter.text()),
            skewback_brace=angle(s.skewback_brace.text()),
            car_rails=angle(s.car_rails.text()) if s.car_rails is not None else None,
            overhead_hoist=(
                i_beam(s.overhead_hoist.text()) if s.overhead_hoist is not None else None
            ),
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
        if self.burner_head >= self.ledge:
            raise ValueError("the burners don't fit under the hearth beside the car")
        self.refuse_shared()

    # --- the outline ---------------------------------------------------------------------------

    @property
    def half_opening(self) -> float:
        return self.opening / 2

    @property
    def ledge(self) -> float:
        """The fixed hearth each side of the car, and the wall standing in beside the opening."""
        return (self.width - self.opening) / 2

    @property
    def face(self) -> float:
        """y of the face the door closes on."""
        return -self.reveal

    @property
    def front(self) -> float:
        """y of the door's outside."""
        return -self.reveal - self.door

    @property
    def frame_top(self) -> float:
        """z of the frame's top: the top ties stand on the front wall's top, where the
        photograph shows steel across the face."""
        return self.front_top + self.top_tie.leg

    @property
    def frame_width(self) -> float:
        """Across the kiln over the posts' steel."""
        return self.outside_width + 2 * self.corner.thickness

    @property
    def frame_depth(self) -> float:
        """Front to back over the posts' steel: the front right post stands on the door's
        extension, so this is with the door closed."""
        return self.back - self.front + 2 * self.corner.thickness

    @property
    def frame_height(self) -> float:
        """The ground to the frame's top."""
        return self.frame_top - self.ground

    @property
    def overall_width(self) -> float:
        """Across the kiln over everything: an angle laid against a flat face of brick has
        its other leg standing off it, so each side's skewback brace stands its level leg
        outside the posts, less the posts' own thickness."""
        return self.frame_width + 2 * (self.skewback_brace.leg - self.corner.thickness)

    @property
    def overall_depth(self) -> float:
        """Front to back over everything, the door closed: the back top tie's level leg
        stands outside the back posts."""
        return self.frame_depth + self.top_tie.leg - self.corner.thickness

    @property
    def door_curve(self) -> Curve:
        """The face arch's inside."""
        return Curve(self.opening, self.opening_height, self.opening_rise)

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

    # --- the spaces and the ports ------------------------------------------------------------

    @property
    def opening_area(self) -> float:
        """The door opening: to its springing and the segment under the face arch."""
        return self.opening * self.opening_height + self.door_curve.segment_area

    @property
    def chamber_volume(self) -> float:
        """The space the burners heat: the chamber and the door opening's throat."""
        return self.section_area * self.depth + self.opening_area * self.reveal

    @property
    def port_x(self) -> float:
        """x of the right side's burner ports: the middle of the hearth beside the car."""
        return self.half_opening + self.ledge / 2


CarSolid = Solid[CarGeometry]
"""Parts' kinds: floor, floor-backup, wall, wall-backup, front, face-arch, skewback, arch,
arch-backup, extension, door, damper, steel, burner, manifold."""


def _face_arch(g: CarGeometry) -> bd.Part:
    """The door arch's ring through the front wall: between its inside and outside circles,
    ended each side by the seat that runs from the opening's top corner, leaning the skew."""
    c, y0, y1 = g.door_curve, g.face, 0.0
    ring = less(barrel(c, g.ring, y0, y1), barrel(c, 0.0, y0 - 1.0, y1 + 1.0))
    reach = 2 * (c.radius + g.ring)
    dx, dz = reach * math.sin(g.door_skew), reach * math.cos(g.door_skew)
    h, s = g.half_opening, c.springing
    return common(ring, profile([(h, s), (h + dx, s + dz), (-h - dx, s + dz), (-h, s)], y0, y1))


def _front(g: CarGeometry) -> tuple[bd.Part, bd.Part, bd.Part]:
    """The front wall's left and right halves, each between a side wall and the opening and
    across that side wall's top, and the face arch between them. The ring's top is the wall's
    top, so the halves meet only along the crown."""
    c, out = g.door_curve, g.outside_width / 2
    ring = _face_arch(g)
    under = under_arch(c, g.half_opening, g.front_top, g.face - 1.0, 1.0)
    halves: list[bd.Part] = []
    for side in (-1, 1):
        x0, x1 = sorted((side * g.half_opening, side * g.half))
        wall = box((x0, g.face, g.bottom), (x1, 0.0, g.height))
        x0, x1 = sorted((0.0, side * out))
        wall = plus(wall, box((x0, g.face, g.height), (x1, 0.0, g.front_top)))
        halves.append(less(less(wall, under), ring))
    return halves[0], halves[1], ring


def _front_parts(
    g: CarGeometry, material: str
) -> tuple[list[KilnPart], list[KilnPart], list[KilnPart]]:
    """Front wall halves and radial door face arch laid brick by brick."""
    left_mask, right_mask, ring_solid = _front(g)
    out = g.outside_width / 2
    left_parts = laid.coursed_wall_parts(
        "front wall left",
        "front",
        material,
        (-out, g.face, g.bottom),
        (0.0, 0.0, g.front_top),
        "x",
        mask=left_mask,
    )
    right_parts = laid.coursed_wall_parts(
        "front wall right",
        "front",
        material,
        (0.0, g.face, g.bottom),
        (out, 0.0, g.front_top),
        "x",
        mask=right_mask,
    )
    sweep = math.atan2(g.ring_corner[0], g.ring_corner[1] - g.door_curve.centre)
    ring_parts = laid.radial_arch_parts(
        "door arch",
        "face-arch",
        material,
        ring_solid,
        g.door_curve.centre,
        sweep,
        g.door_curve.radius + g.ring,
        g.face,
        0.0,
        max_y_rings=1,
    )
    return left_parts, right_parts, ring_parts


def _side_wall(
    g: CarGeometry, side: int, hot: str, cold: str
) -> tuple[list[KilnPart], list[KilnPart]]:
    """A side wall's hot face and its backup laid course by course."""
    name = "left" if side < 0 else "right"
    inner, mid, outer = g.half, g.half + g.wall, g.outside_width / 2
    x0, x1 = sorted((side * inner, side * mid))
    x2, x3 = sorted((side * mid, side * outer))
    return (
        laid.coursed_wall_parts(
            f"{name} wall", "wall", hot, (x0, g.face, g.bottom), (x1, g.back, g.height), "y"
        ),
        laid.coursed_wall_parts(
            f"{name} wall backup",
            "wall-backup",
            cold,
            (x2, g.face, g.bottom),
            (x3, g.back, g.height),
            "y",
        ),
    )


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
            hot, cold = bore_ports(g, math.copysign(g.port_x, x0 + x1), hot, cold)
        out.append((name, hot, cold))
    return out


def _door(g: CarGeometry, door_mat: str, ext_mat: str) -> tuple[list[KilnPart], list[KilnPart]]:
    """The door brick courses (relieved for front left post) and extension bricks."""
    out = g.outside_width / 2
    t, leg = g.corner.thickness, g.corner.leg
    relief = box((-out - t, g.face - t, g.ground), (-out - t + leg, g.face, g.frame_top))
    door = laid.coursed_wall_parts(
        "door",
        "door",
        door_mat,
        (-out, g.front, -g.below),
        (out - g.extension, g.face, g.front_top),
        "x",
        cutters=[relief],
    )
    extension = laid.coursed_wall_parts(
        "door extension",
        "extension",
        ext_mat,
        (out - g.extension, g.front, g.bottom),
        (out, g.face, g.front_top),
        "x",
    )
    return door, extension


def frame_members(g: CarGeometry) -> tuple[Steel, ...]:
    """The angle-iron frame, member by member (Olsen Fig. 6-69, and the steel Fig. 6-61 shows).

    Four posts stand from the ground to the frame's top, each wrapping a corner of the brick:
    the back two, the front right round the door's extension, as the photograph shows steel
    over it, and the front left round the corner of the face, where Olsen's patent for the
    kits' frame hangs the door in front of the post (Des. 251,248); the door's back is relieved
    over that post's leg. Between the posts, along each side and across the back: a tie at the
    ground, an angle under the floor's edge with its other leg up the outside, an angle behind
    each skewback (the sides only), and a tie at the top. The front has only its top tie, lying
    on the front wall's top: the car rolls out below. That tie runs from the front left post to
    the right side's top tie, which passes it on its way to the front right post, 7 in further
    forward on the door's extension. Every member touches another; the test holds that."""
    out = g.outside_width / 2
    post, t = g.corner, g.corner.thickness
    tall = g.frame_top - g.ground
    members: list[Steel] = [
        Member(
            "front left post", "corner", post, (-out - t, g.face - t, g.ground), "z", tall, (1, 1)
        ),
        Member(
            "front right post", "corner", post, (out + t, g.front - t, g.ground), "z", tall, (-1, 1)
        ),
        Member(
            "back left post", "corner", post, (-out - t, g.back + t, g.ground), "z", tall, (1, -1)
        ),
        Member(
            "back right post", "corner", post, (out + t, g.back + t, g.ground), "z", tall, (-1, -1)
        ),
    ]
    # Along each side the members run between the posts' legs on that face
    back_end = g.back + t - post.leg
    starts = ((-1, "left", g.face - t + post.leg), (1, "right", g.front - t + post.leg))
    levels = (
        ("top tie", "top tie", g.top_tie, g.front_top),
        ("floor angle", "floor perimeter", g.floor_perimeter, None),
        ("bottom tie", "bottom tie", g.bottom_tie, g.ground),
    )
    for side, name, start in starts:
        run = back_end - start
        for label, role, section, z in levels:
            low = g.bottom - section.thickness if z is None else z
            heel = (side * (out + section.thickness), start, low)
            members.append(Member(f"{name} {label}", role, section, heel, "y", run, (-side, 1)))
        brace = g.skewback_brace
        members.append(
            Member(
                f"{name} skewback brace",
                "skewback brace",
                brace,
                (side * out, start, g.height),
                "y",
                run,
                (side, 1),
            )
        )
    # Across the kiln a member stops short of the posts' legs and of the side members'
    for label, role, section, z in levels:
        reach = out + min(t - post.leg, section.thickness - section.leg)
        low = g.bottom - section.thickness if z is None else z
        if role == "top tie":
            # Standing on the front wall's top, from the left post's leg to the level leg of
            # the right side's tie; and against the arch's end at the back
            across = 2 * out + section.thickness - section.leg
            members.append(
                Member(f"front {label}", role, section, (-out, g.face, low), "x", across, (1, 1))
            )
            members.append(
                Member(
                    f"back {label}", role, section, (-reach, g.back, low), "x", 2 * reach, (1, 1)
                )
            )
            continue
        heel = (-reach, g.back + section.thickness, low)
        members.append(Member(f"back {label}", role, section, heel, "x", 2 * reach, (-1, 1)))
    if g.car_rails is not None:
        rail_sec = g.car_rails
        rail_x = max(0.25 * g.opening, g.half_opening - 3.0 * IN)
        y_start = g.face - g.depth
        y_end = g.back + g.bottom_tie.thickness - g.bottom_tie.leg
        for side, label in ((-1, "left"), (1, "right")):
            members.append(
                TrackRail(
                    f"{label} car rail",
                    "car rail",
                    rail_sec,
                    (side * rail_x, y_start, g.ground),
                    "y",
                    y_end - y_start,
                )
            )
    if g.overhead_hoist is not None:
        hoist = g.overhead_hoist
        span = 2.0 * (out + 24.0 * IN)
        y_center = g.face + hoist.flange / 2.0
        z_center = g.frame_top + hoist.depth / 2.0
        members.append(
            IBeamMember(
                "overhead hoist beam",
                "hoist beam",
                hoist,
                (-span / 2.0, y_center, z_center),
                "x",
                span,
            )
        )
    return tuple(members)


def build(kiln: UpdraftCarKiln) -> CarSolid:
    """The kiln's solid, part by part."""
    g = CarGeometry.of(kiln)
    hot, cold = kiln.chamber.material.text(), kiln.chamber.backup_material.text()
    floor, under = kiln.floor.material.text(), kiln.floor.backup_material.text()

    parts: list[KilnPart] = []
    for name, top, base in _floors(g):
        parts.append(KilnPart(name, "floor", floor, top))
        parts.append(KilnPart(f"{name} backup", "floor-backup", under, base))
    for side in (-1, 1):
        face, backing = _side_wall(g, side, hot, cold)
        parts += face
        parts += backing
    back, back_backing = back_wall_parts(g, hot, cold)
    front_left, front_right, face_arch = _front_parts(g, hot)
    ring, ring_backing = arch_ring_parts(
        g, kiln.arch.material.text(), kiln.arch.backup_material.text()
    )
    door, extension = _door(g, kiln.door.material.text(), hot)
    parts += [
        *back,
        *back_backing,
        *front_left,
        *front_right,
        *face_arch,
        KilnPart("left skewback", "skewback", hot, skewback(g, -1)),
        KilnPart("right skewback", "skewback", hot, skewback(g, 1)),
        *ring,
        *ring_backing,
        *extension,
        *door,
        KilnPart("damper", "damper", kiln.flues.damper_material.text(), damper_slab(g)),
    ]
    parts += [KilnPart(m.name, "steel", STEEL, m.solid) for m in frame_members(g)]
    burners, manifolds = burner_parts(g, g.port_x)
    model = kiln.burners.model.text()
    parts += [KilnPart(name, "burner", model, body) for name, body in burners]
    parts += [KilnPart(name, "manifold", TUBE, tube) for name, tube in manifolds]
    if kiln.plumbing is not None:
        x_hdr = -g.outside_width / 2 - 0.18
        z_hdr = max(0.25, g.height * 0.20)
        topo_s = kiln.plumbing.topology.text()
        topo: PlumbingTopology = (
            topo_s  # type: ignore[assignment]
            if topo_s in ("venturi", "power-burner", "forced-air-pipe", "oil-drip")
            else "venturi"
        )
        parts += plumbing_parts(
            header_start=(x_hdr, g.port_rows[0], z_hdr),
            header_axis="y",
            header_length=max(0.25, g.port_rows[-1] - g.port_rows[0]),
            burner_anchors=tuple((-g.outside_width / 2, y, z_hdr) for y in g.port_rows),
            topology=topo,
        )
    return Solid(g, tuple(parts))
