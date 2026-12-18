"""An updraft box kiln on a fixed floor, closed by a hinged door: Olsen's kit as his patent
draws its frame.

The model, its geometry and its solid. The steel is Olsen's design patent for the kits' frame
(US Des. 251,248, 1979): five figures of a frame with a fixed floor on joists and one hinged
door, and no sizes. The sizes are the maker's page's for the kit as sold and Olsen's for the
frame's angles (The Kiln Book, 4th ed., p.174); the door's seat, hinges and locks are his
Figs 6-70, 6-73 and 6-74 (pp.175-176). docs/modeling/olsen-50-patent-figures.md is the
ledger. The brick box, its arch, its ports and its flues are what every Olsen updraft has
(``updraft``); the car kiln (``updraft_car``), one kiln as built, differs from this one in
its front and its floor.

**The front is the door** (Olsen's "butt door", p.176): there is no front wall. The side
walls' hot face ends at the door's back, and the door laps those ends and the arch's hot
ring's end. The walls' backup brick runs on forward beside the door's edges as far as its
outside (Fig. 6-70), so the front posts wrap brick and the closed door is flush with them.
The door hangs clear of everything but its hinges: a gap beside each edge, which its swing
needs, and one under it and over it. The gaps are open joints here; nothing packs them.

**Outside the posts.** The posts' steel is the kiln's 5 ft by 6 ft. An angle laid against a
flat face of brick has its other leg standing off it, so the skewback braces along the sides
and the back's two upper members stand a leg's width outside the posts (``proud``), and the
latches' sleeves, longer than the post's leg they are welded to, pass the corner.

**The floor** is one fixed floor, a hot layer on a backup layer, from the door's outside to the
back wall, with the burner ports bored up through it each side of the setting. It lies on the
floor angle's level leg round its edge and on joists across the kiln.

**The frame** (``frame_members``): a post up each corner; a ring of ties at the posts' tops; a
second ring behind the skewbacks, along the sides and across the back; a ring of angle round
the floor with its level leg under the brick; joists across the kiln between the side floor
angles, one midway between each pair of burner ports so that no port opens over steel; and a
ring of ties at the ground.

**The door's steel** (``door_members``): its own frame of angle round the door's outside
edges, one leg on the face and one up the edge, and one brace corner to corner, from the hinge
side's top to the latch side's bottom. It hangs on the front left post by a line of hinges in
the gap between that post's leg and the door's frame, and is held shut by latches on the front
right post: a pipe sleeve on the post's face with a rod through it whose end bears on the
door's frame (``hardware``).

The frame of reference: x runs across the width (the kiln's right is +x), y from the door's
back (0) to the back wall, z up from the floor's top. Lengths here are metres.

Not modelled: the sheet metal the kit is skinned with, the damper's guide, the gas train and
the pilot, the hooked handles and the cam ends of the latch rods, the hinges' two halves,
mortar joints and bricks one by one. The steel is laid out, not sized: no load is carried to
it yet.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any, Literal

import build123d as bd

from kilndesigner.resolved import laid
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.plumbing import PlumbingConfig, PlumbingTopology, plumbing_parts
from kilndesigner.resolved.solid import MM, KilnPart, Solid, box, fresh, plus
from kilndesigner.resolved.steel import Angle, Diagonal, Member, Steel, angle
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

PIPE = "steel pipe and rod"


class BoxDoor(Strict):
    thickness: Value
    side_gap: Value  # between the door's steel and the brick beside it, each side
    sill_gap: Value  # under the door's steel over the floor, and over it under the top tie
    material: Value


class BoxFrame(Strict):
    """The angle-iron frame (Olsen Fig. 6-69; the patent's figures): each member's rolled
    section by name, and how high the frame stands the floor's underside off the ground."""

    corner: Value
    top_tie: Value
    bottom_tie: Value
    floor_perimeter: Value
    skewback_brace: Value
    floor_joist: Value
    door_frame: Value
    door_brace: Value
    stand: Value


class DoorHardware(Strict):
    """The hinges and the latches, each drawn as plain round bar."""

    hinges: Value
    hinge_length: Value
    latches: Value
    # The top and bottom latches' place, as a share of the door's height from its ends
    latch_from_end: Value
    latch_sleeve: Value  # the pipe welded to the post, along the kiln's face
    latch_reach: Value  # the rod's bearing end beyond the sleeve, over the door's frame
    pipe: Value  # the sleeves', across
    rod: Value


class UpdraftBoxKiln(Resolved):
    kind: Literal["updraft-box"]
    chamber: UpdraftChamber
    arch: UpdraftArch
    floor: Floor
    door: BoxDoor
    setting: UpdraftSetting
    burners: FloorBurners
    flues: ExitFlues
    frame: BoxFrame
    hardware: DoorHardware
    shell: UpdraftShell
    load: Load
    site: Site
    rating: Rating
    plumbing: PlumbingConfig | None = None
    printed: KitPrinted = KitPrinted()


@dataclass(frozen=True)
class BoxGeometry(UpdraftGeometry):
    """The box kiln's sizes, all worked from the model's values (m): y is 0 at the door's
    back, where the walls' hot face ends."""

    side_gap: float
    sill_gap: float
    floor_joist: Angle
    door_frame: Angle
    door_brace: Angle
    hinges: int
    hinge_length: float
    latches: int
    latch_from_end: float
    latch_sleeve: float
    latch_reach: float
    pipe: float
    rod: float

    @staticmethod
    def of(kiln: UpdraftBoxKiln) -> BoxGeometry:
        s, h = kiln.frame, kiln.hardware
        shared: dict[str, Any] = dict(
            shared_sizes(
                kiln.chamber, kiln.arch, kiln.floor, kiln.setting, kiln.burners, kiln.flues
            )
        )
        g = BoxGeometry(
            **shared,
            door=kiln.door.thickness.metres(),
            side_gap=kiln.door.side_gap.metres(),
            sill_gap=kiln.door.sill_gap.metres(),
            stand=s.stand.metres(),
            corner=angle(s.corner.text()),
            top_tie=angle(s.top_tie.text()),
            bottom_tie=angle(s.bottom_tie.text()),
            floor_perimeter=angle(s.floor_perimeter.text()),
            skewback_brace=angle(s.skewback_brace.text()),
            floor_joist=angle(s.floor_joist.text()),
            door_frame=angle(s.door_frame.text()),
            door_brace=angle(s.door_brace.text()),
            hinges=h.hinges.count(),
            hinge_length=h.hinge_length.metres(),
            latches=h.latches.count(),
            latch_from_end=h.latch_from_end.number(),
            latch_sleeve=h.latch_sleeve.metres(),
            latch_reach=h.latch_reach.metres(),
            pipe=h.pipe.metres(),
            rod=h.rod.metres(),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        """Say why, rather than build a kiln that can't stand, be fired or be shut."""
        self.refuse_shared()
        if (
            self.setting_width >= self.width
            or self.setting_depth > self.depth
            or self.setting_height > self.curve.inside(self.setting_width / 2)
        ):
            raise ValueError(
                "the setting must stand inside the chamber, its top corners under the arch"
            )
        if self.per_side < 1 or max(self.port_diameter, self.burner_head) >= self.space:
            raise ValueError("the burner ports don't fit the floor beside the setting")
        if self.per_side > 1 and (
            self.port_pitch - max(self.port_diameter, self.burner_head) <= self.floor_joist.leg
        ):
            raise ValueError(
                "a floor joist doesn't fit between the burner ports: a port would open over steel"
            )
        if self.door_lap <= 0:
            raise ValueError(
                "the door must lap the walls' ends: a smaller gap beside it, or a thicker wall"
            )
        if self.door_swing >= self.side_gap + self.door_frame.thickness:
            raise ValueError(
                "the door can't swing: its back corner on the latch side sweeps wider than "
                "the gap beside it"
            )
        if self.door_top < self.height + self.rise:
            raise ValueError("the door must cover the chamber's whole front, to the arch's crown")
        if self.door_frame.thickness != self.corner.thickness:
            raise ValueError(
                "the door's frame and the corner posts must be one thickness: the closed "
                "door's steel is flush with the posts'"
            )
        if self.hinge_gap <= 0:
            raise ValueError(
                "the corner post's leg reaches across the door's steel: a narrower post, or "
                "more brick or gap beside the door"
            )
        if self.hinges < 1 or self.hinges * self.hinge_length > self.door_top - self.door_bottom:
            raise ValueError("the hinges don't fit up the door's edge")
        if self.latches < 1 or not 0 < self.rod <= self.pipe:
            raise ValueError("a latch is a rod through a pipe sleeve, at least one of them")
        if self.latch_reach <= self.hinge_gap:
            raise ValueError(
                "the latch's rod doesn't reach the door's frame from its sleeve on the post"
            )
        if not 0 < self.latch_from_end < 0.5:
            raise ValueError(
                "the end latches stand between the door's ends and its middle: a share of its "
                "height under a half"
            )

    # --- the outline ---------------------------------------------------------------------------

    @property
    def face(self) -> float:
        """y of the face the door closes on: the ends of the walls' hot face."""
        return 0.0

    @property
    def front(self) -> float:
        """y of the door's outside, and of the brick carried forward beside it."""
        return -self.door

    @property
    def frame_top(self) -> float:
        """z of the frame's top: the top ring is level with the arch's outside at the crown."""
        return self.top

    @property
    def frame_width(self) -> float:
        """Across the kiln over the posts' steel."""
        return self.outside_width + 2 * self.corner.thickness

    @property
    def frame_depth(self) -> float:
        """Front to back over the posts' steel; the closed door's steel is flush with it."""
        return self.back - self.front + 2 * self.corner.thickness

    @property
    def frame_height(self) -> float:
        """The ground to the frame's top."""
        return self.frame_top - self.ground

    @property
    def brace_proud(self) -> float:
        """How far a side's skewback brace stands outside the posts: its level leg, off the
        brick it is laid against, less the posts' own thickness."""
        return self.skewback_brace.leg - self.corner.thickness

    @property
    def latch_proud(self) -> float:
        """How far a latch passes the front right post's corner: its sleeve starts at the tip
        of the post's leg and is longer than the leg, and its rod stands out of the sleeve."""
        return self.latch_sleeve + self.latch_reach - self.corner.leg

    @property
    def overall_width(self) -> float:
        """Across the kiln over everything: the posts, the skewback braces' legs each side,
        and the latches on the right where they pass the corner further."""
        return self.frame_width + self.brace_proud + max(self.brace_proud, self.latch_proud)

    @property
    def overall_depth(self) -> float:
        """Front to back over everything: behind the posts, the back top tie's and the back
        skewback brace's level legs; in front of them, the door brace's standing leg and the
        hinges' and latches' round."""
        t = self.corner.thickness
        back = max(self.top_tie.leg, self.skewback_brace.leg) - t
        front = max(self.door_brace.leg - t, self.pipe)
        return self.frame_depth + back + front

    @property
    def space(self) -> float:
        """The combustion space each side of the setting."""
        return (self.width - self.setting_width) / 2

    @property
    def port_x(self) -> float:
        """x of the right side's burner ports: the middle of the space beside the setting."""
        return self.half - self.space / 2

    @property
    def chamber_volume(self) -> float:
        """The space the burners heat."""
        return self.section_area * self.depth

    # --- the door ------------------------------------------------------------------------------

    @property
    def door_edge(self) -> float:
        """x of the door's brick's right edge: inside the walls' backup, the gap beside the
        door and its frame's steel."""
        return self.outside_width / 2 - self.backup - self.side_gap - self.door_frame.thickness

    @property
    def door_bottom(self) -> float:
        """z of the door's brick's underside, on its frame's bottom rail over the sill gap."""
        return self.sill_gap + self.door_frame.thickness

    @property
    def door_top(self) -> float:
        """z of the door's brick's top: under its frame's top rail, the gap and the top tie."""
        return self.frame_top - self.top_tie.leg - self.sill_gap - self.door_frame.thickness

    @property
    def front_top(self) -> float:
        """z of the top of the door's steel."""
        return self.door_top + self.door_frame.thickness

    @property
    def door_lap(self) -> float:
        """How far the door's brick laps the end of each side wall's hot face."""
        return self.door_edge - self.half

    @property
    def seal_distance(self) -> float:
        """Along the joint from the chamber's hot face to the door frame's steel: out across
        the wall's end to the door's edge, then forward along that edge to the frame's leg.
        How far the metal is from the heat, not a seal: the joint runs on past the leg, open
        to the room."""
        return self.door_lap + max(self.door - self.door_frame.leg, 0.0)

    @property
    def post_leg(self) -> float:
        """x of the tip of the front right post's leg on the kiln's face."""
        return self.outside_width / 2 + self.corner.thickness - self.corner.leg

    @property
    def hinge_gap(self) -> float:
        """Between a front post's leg and the door's steel, both on the kiln's face: where the
        hinges' line is on the left, and what a latch's rod crosses on the right."""
        return self.post_leg - (self.door_edge + self.door_frame.thickness)

    @property
    def hinge_x(self) -> float:
        """x of the hinges' line: midway in the gap between the front left post's leg and the
        door's steel."""
        return -(self.post_leg + self.door_edge + self.door_frame.thickness) / 2

    @property
    def hardware_y(self) -> float:
        """y of the hinges' and the latches' centre lines: standing on the steel's face."""
        return self.front - self.corner.thickness - self.pipe / 2

    @property
    def door_swing(self) -> float:
        """How much wider than the door's own brick its back corner on the latch side sweeps
        as the door opens about the hinges' line: what the gap beside the door must clear."""
        reach = self.door_edge - self.hinge_x
        return math.hypot(reach, self.hardware_y) - reach

    @property
    def hinge_levels(self) -> tuple[float, ...]:
        """z of each hinge's middle, evenly up the door."""
        tall = self.door_top - self.door_bottom
        return tuple(self.door_bottom + (i + 0.5) * tall / self.hinges for i in range(self.hinges))

    @property
    def latch_levels(self) -> tuple[float, ...]:
        """z of each latch: the top and bottom ones the model's share of the door's height
        from its ends, any others evenly between; one alone at the middle."""
        tall = self.door_top - self.door_bottom
        if self.latches == 1:
            return (self.door_bottom + tall / 2,)
        between = (1 - 2 * self.latch_from_end) / (self.latches - 1)
        return tuple(
            self.door_bottom + (self.latch_from_end + i * between) * tall
            for i in range(self.latches)
        )

    @property
    def joist_rows(self) -> tuple[float, ...]:
        """y of each floor joist's middle: midway between each pair of burner ports."""
        rows = self.port_rows
        return tuple((a + b) / 2 for a, b in itertools.pairwise(rows))


BoxSolid = Solid[BoxGeometry]
"""Parts' kinds: floor, floor-backup, wall, wall-backup, extension (the walls' backup carried
forward beside the door), skewback, arch, arch-backup, door, damper, steel, hardware, burner,
manifold."""


def _side_wall(
    g: BoxGeometry, side: int, hot_mat: str, cold_mat: str
) -> tuple[list[KilnPart], list[KilnPart], list[KilnPart]]:
    """A side wall's hot face, backup, and forward return laid course by course."""
    name = "left" if side < 0 else "right"
    inner, mid, outer = g.half, g.half + g.wall, g.outside_width / 2
    x0, x1 = sorted((side * inner, side * mid))
    x2, x3 = sorted((side * mid, side * outer))
    hot = [
        *laid.coursed_wall_parts(
            f"{name} wall", "wall", hot_mat, (x0, 0.0, g.bottom), (x1, g.back, g.height), "y"
        ),
        *laid.coursed_wall_parts(
            f"{name} wall foot", "wall", hot_mat, (x0, g.front, g.bottom), (x1, 0.0, 0.0), "y"
        ),
    ]
    cold = [
        *laid.coursed_wall_parts(
            f"{name} wall backup",
            "wall-backup",
            cold_mat,
            (x2, 0.0, g.bottom),
            (x3, g.back, g.height),
            "y",
        ),
        *laid.coursed_wall_parts(
            f"{name} wall backup foot",
            "wall-backup",
            cold_mat,
            (x2, g.front, g.bottom),
            (x3, 0.0, 0.0),
            "y",
        ),
    ]
    ret = laid.coursed_wall_parts(
        f"{name} return", "extension", cold_mat, (x2, g.front, 0.0), (x3, 0.0, g.height), "y"
    )
    return hot, cold, ret


def _floor(g: BoxGeometry) -> tuple[bd.Part, bd.Part]:
    """The floor's two layers between the walls, from the door's outside to the back wall,
    bored for the burners each side."""
    hot = box((-g.half, g.front, -g.floor), (g.half, g.depth, 0.0))
    cold = box((-g.half, g.front, g.bottom), (g.half, g.depth, -g.floor))
    for side in (-1, 1):
        hot, cold = bore_ports(g, side * g.port_x, hot, cold)
    return hot, cold


def _door(g: BoxGeometry, material: str) -> list[KilnPart]:
    """The door's brick laid course by course inside its frame's steel."""
    return laid.coursed_wall_parts(
        "door",
        "door",
        material,
        (-g.door_edge, g.front, g.door_bottom),
        (g.door_edge, 0.0, g.door_top),
        "x",
    )


def frame_members(g: BoxGeometry) -> tuple[Member, ...]:
    """The kiln's own frame, member by member (the patent's Figs 1 to 5; Olsen Fig. 6-69).

    Four posts stand from the ground to the frame's top, each wrapping a corner of the brick;
    the front two wrap the backup brick carried forward beside the door. Between the posts
    there are four rings. At the top, ties on all four sides: the back one against the arch's
    end with its level leg outward, the front one over the door with its level leg inward. At
    the springing, an angle behind each skewback and one across the back, its upright leg
    against the brick; none across the front, where the door closes. Round the floor, an
    angle on all four sides, its level leg under the brick's edge and its other leg up the
    outside. At the ground, ties on all four sides. The joists run across the kiln between the
    side floor angles' level legs, their own level legs up, flush with those, one midway
    between each pair of burner ports. Every member touches another; the test holds that."""
    out = g.outside_width / 2
    post, t = g.corner, g.corner.thickness
    tall = g.frame_top - g.ground
    corners = (
        ("front left", -1, g.front - t, 1),
        ("front right", 1, g.front - t, 1),
        ("back left", -1, g.back + t, -1),
        ("back right", 1, g.back + t, -1),
    )
    members = [
        Member(
            f"{name} post", "corner", post, (side * (out + t), y, g.ground), "z", tall, (-side, way)
        )
        for name, side, y, way in corners
    ]
    low = g.frame_top - g.top_tie.leg
    under = g.bottom - g.floor_perimeter.thickness
    # Along each side the members run between the posts' legs on that face
    start, end = g.front - t + post.leg, g.back + t - post.leg
    run = end - start
    levels = (
        ("top tie", "top tie", g.top_tie, low),
        ("floor angle", "floor perimeter", g.floor_perimeter, under),
        ("bottom tie", "bottom tie", g.bottom_tie, g.ground),
    )
    for side, name in ((-1, "left"), (1, "right")):
        for label, role, section, z in levels:
            heel = (side * (out + section.thickness), start, z)
            members.append(Member(f"{name} {label}", role, section, heel, "y", run, (-side, 1)))
        members.append(
            Member(
                f"{name} skewback brace",
                "skewback brace",
                g.skewback_brace,
                (side * out, start, g.height),
                "y",
                run,
                (side, 1),
            )
        )
    # Across the kiln a member stops short of the posts' legs and of the side members'
    for label, role, section, z in levels:
        reach = out + min(t - post.leg, section.thickness - section.leg)
        front = (-reach, g.front - section.thickness, z)
        members.append(Member(f"front {label}", role, section, front, "x", 2 * reach, (1, 1)))
        if role == "top tie":
            # Against the arch's end, which stands as high as the frame at the crown
            members.append(
                Member(f"back {label}", role, section, (-reach, g.back, z), "x", 2 * reach, (1, 1))
            )
            continue
        back = (-reach, g.back + section.thickness, z)
        members.append(Member(f"back {label}", role, section, back, "x", 2 * reach, (-1, 1)))
    brace = g.skewback_brace
    reach = out + t - post.leg
    members.append(
        Member(
            "back skewback brace",
            "skewback brace",
            brace,
            (-reach, g.back, g.height),
            "x",
            2 * reach,
            (1, 1),
        )
    )
    joist = g.floor_joist
    reach = out + g.floor_perimeter.thickness - g.floor_perimeter.leg
    members += [
        Member(
            f"floor joist {i}",
            "floor joist",
            joist,
            (-reach, y - joist.leg / 2, g.bottom),
            "x",
            2 * reach,
            (1, -1),
        )
        for i, y in enumerate(g.joist_rows, start=1)
    ]
    return tuple(members)


def door_members(g: BoxGeometry) -> tuple[Steel, ...]:
    """The door's own steel (the patent's Figs 1 and 4; Olsen Fig. 6-69): a stile up each
    edge, a rail across the top and the bottom between the stiles' face legs, each with one
    leg on the door's outside and one on its edge, and a brace laid on the face inside them,
    from the hinge side's top corner to the latch side's bottom one, one leg standing off."""
    section, t, leg = g.door_frame, g.door_frame.thickness, g.door_frame.leg
    edge = g.door_edge + t
    face = g.front - t
    low, high = g.door_bottom - t, g.door_top + t
    inside = ((-edge + leg, low + leg), (edge - leg, high - leg))
    return (
        Member(
            "door hinge stile", "door frame", section, (-edge, face, low), "z", high - low, (1, 1)
        ),
        Member(
            "door latch stile", "door frame", section, (edge, face, low), "z", high - low, (-1, 1)
        ),
        Member(
            "door top rail",
            "door frame",
            section,
            (-edge + leg, face, high),
            "x",
            2 * (edge - leg),
            (1, -1),
        ),
        Member(
            "door bottom rail",
            "door frame",
            section,
            (-edge + leg, face, low),
            "x",
            2 * (edge - leg),
            (1, 1),
        ),
        Diagonal(
            "door brace",
            "door brace",
            g.door_brace,
            (inside[0][0], inside[1][1]),
            (inside[1][0], inside[0][1]),
            g.front,
            -1,
            inside,
        ),
    )


def steel(g: BoxGeometry) -> tuple[Steel, ...]:
    """All the angle in the kiln: its frame and the door's."""
    return (*frame_members(g), *door_members(g))


def _round(radius: float, low: float, high: float) -> bd.Part:
    """A plain round bar standing along z from low to high, about the origin (mm)."""
    return bd.Pos(0, 0, (low + high) / 2 * MM) * bd.Cylinder(radius * MM, (high - low) * MM)


def _hardware(g: BoxGeometry) -> list[tuple[str, bd.Part]]:
    """The hinges, each one plain round up the hinges' line, and the latches, each a sleeve
    along the face from the front right post's leg outward with its rod through it, the rod's
    end over the door's frame."""
    out: list[tuple[str, bd.Part]] = []
    y = g.hardware_y
    for i, z in enumerate(g.hinge_levels, start=1):
        bar = _round(g.pipe / 2, z - g.hinge_length / 2, z + g.hinge_length / 2)
        out.append((f"hinge {i}", bd.Pos(g.hinge_x * MM, y * MM, 0) * bar))
    start = g.post_leg
    for i, z in enumerate(g.latch_levels, start=1):
        sleeve = _round(g.pipe / 2, start, start + g.latch_sleeve)
        rod = _round(g.rod / 2, start - g.latch_reach, start + g.latch_sleeve + g.latch_reach)
        # Drawn standing, then laid along x
        latch = bd.Pos(0, y * MM, z * MM) * bd.Rot(0, 90, 0) * plus(sleeve, rod)
        out.append((f"latch {i}", latch))
    return out


def build(kiln: UpdraftBoxKiln) -> BoxSolid:
    """The kiln's solid, part by part."""
    g = BoxGeometry.of(kiln)
    hot, cold = kiln.chamber.material.text(), kiln.chamber.backup_material.text()
    floor, floor_backup = _floor(g)
    parts: list[KilnPart] = [
        KilnPart("floor", "floor", kiln.floor.material.text(), floor),
        KilnPart("floor backup", "floor-backup", kiln.floor.backup_material.text(), floor_backup),
    ]
    for side in (-1, 1):
        face, backing, forward = _side_wall(g, side, hot, cold)
        parts += face
        parts += backing
        parts += forward
    back, back_backing = back_wall_parts(g, hot, cold)
    ring, ring_backing = arch_ring_parts(
        g, kiln.arch.material.text(), kiln.arch.backup_material.text()
    )
    parts += [
        *back,
        *back_backing,
        KilnPart("left skewback", "skewback", hot, skewback(g, -1)),
        KilnPart("right skewback", "skewback", hot, skewback(g, 1)),
        *ring,
        *ring_backing,
        *_door(g, kiln.door.material.text()),
        KilnPart("damper", "damper", kiln.flues.damper_material.text(), damper_slab(g)),
    ]
    parts += [KilnPart(m.name, "steel", STEEL, m.solid) for m in steel(g)]
    parts += [KilnPart(name, "hardware", PIPE, body) for name, body in _hardware(g)]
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


def swung(solid: BoxSolid, degrees: float) -> BoxSolid:
    """The same kiln with its door swung open about the hinges' line: the door's brick and
    its steel turned, everything else where it was. For looking at, as the patent's Fig. 1.
    Every part is a new body, so the closed kiln keeps its own."""
    g = solid.geometry
    x, y = g.hinge_x * MM, g.hardware_y * MM
    turn = bd.Pos(x, y, 0) * bd.Rot(0, 0, -degrees) * bd.Pos(-x, -y, 0)
    return Solid(
        g,
        tuple(fresh(p, turn if p.name.startswith("door") else None) for p in solid.parts),
    )
