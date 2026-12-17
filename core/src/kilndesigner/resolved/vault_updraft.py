"""Brick-by-brick OpenCascade models for vaulted updraft & sub-chamber kilns (Wave 4)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import build123d as bd
from pydantic import Field

from kilndesigner.resolved import laid
from kilndesigner.resolved.groundhog import WoodFire
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.solid import MM, KilnPart, Solid, box, cylinder_at, profile

N_ARCH = 9


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class VaultUpdraftChamber(Strict):
    mode: Value  # "ring-arches" | "sub-chamber" | "twin-flues-sloped"
    width: Value
    length: Value
    height_front: Value
    height_back: Value
    crown_front: Value
    crown_back: Value
    wall: Value
    floor_thickness: Value
    floor_rise: Value  # longitudinal rise along +Y (0 for level)
    below_height: Value  # under-floor firebox / sub-chamber clear height
    vault_shape: Value  # "circular" | "sail-dome" | "round-on-legs"
    bays: Value
    bank_material: Value | None = None
    material: Value
    floor_material: Value
    roof_material: Value


class VaultUpdraftFirebox(Strict):
    count: Value  # 1 (single under/front) or 2 (twin front channels)
    length: Value
    width: Value
    height: Value
    wall: Value
    mouth_width: Value
    mouth_height: Value
    mouth_z: Value
    air_width: Value | None = None
    air_height: Value | None = None
    bagwall_height: Value | None = None
    bagwall_thickness: Value | None = None
    ring_arch_count: Value | None = None
    ring_arch_thickness: Value | None = None
    channel_count: Value | None = None
    channel_width: Value | None = None
    grate_bar_count: Value | None = None
    material: Value
    grate_material: Value | None = None


class VaultUpdraftOpenings(Strict):
    door_face: Value  # "front" | "back" | "none"
    door_width: Value
    door_height: Value
    door_material: Value
    floor_flue_count: Value
    floor_flue_width: Value
    floor_flue_length: Value
    exit_count: Value
    exit_size: Value
    corner_exit_count: Value | None = None
    corner_exit_size: Value | None = None


class VaultUpdraftSetting(Strict):
    shelf_width: Value
    shelf_depth: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value


class VaultUpdraftShell(Strict):
    brick_emissivity: Value


class VaultUpdraftPrinted(Strict):
    chamber_width: Value | None = None
    chamber_length: Value | None = None
    crown_height: Value | None = None
    below_height: Value | None = None
    exit_count: Value | None = None


class VaultUpdraftKiln(Resolved):
    """Wood-fired vaulted updraft kiln (Falcone Pompeii, Miravet medieval, Kannofen salt tunnel)."""

    kind: Literal["vault-updraft"]
    brick: BrickModule
    chamber: VaultUpdraftChamber
    firebox: VaultUpdraftFirebox
    openings: VaultUpdraftOpenings
    setting: VaultUpdraftSetting
    fire: WoodFire
    shell: VaultUpdraftShell
    load: Load
    site: Site
    rating: Rating
    printed: VaultUpdraftPrinted = Field(default_factory=VaultUpdraftPrinted)


@dataclass(frozen=True)
class VaultUpdraftGeometry:
    brick_length: float
    brick_width: float
    brick_thickness: float
    mode: Literal["ring-arches", "sub-chamber", "twin-flues-sloped"]
    width: float
    length: float
    height_front: float
    height_back: float
    crown_front: float
    crown_back: float
    wall: float
    floor_thickness: float
    floor_rise: float
    below_height: float
    vault_shape: Literal["circular", "sail-dome", "round-on-legs"]
    bays: int
    has_bank: bool
    fb_count: int
    fb_length: float
    fb_width: float
    fb_height: float
    fb_wall: float
    mouth_width: float
    mouth_height: float
    mouth_z: float
    air_width: float
    air_height: float
    bagwall_height: float
    bagwall_thickness: float
    ring_arch_count: int
    ring_arch_thickness: float
    channel_count: int
    channel_width: float
    grate_bar_count: int
    door_face: Literal["front", "back", "none"]
    door_width: float
    door_height: float
    floor_flue_count: int
    floor_flue_width: float
    floor_flue_length: float
    exit_count: int
    exit_size: float
    corner_exit_count: int
    corner_exit_size: float
    shelf_width: float
    shelf_depth: float
    shelf_thickness: float
    tiers: int
    post_size: float

    @classmethod
    def of(cls, kiln: VaultUpdraftKiln) -> VaultUpdraftGeometry:
        b, c, fb, op, st = kiln.brick, kiln.chamber, kiln.firebox, kiln.openings, kiln.setting
        md = c.mode.text()
        if md not in ("ring-arches", "sub-chamber", "twin-flues-sloped"):
            raise ValueError(
                f"chamber.mode must be 'ring-arches', 'sub-chamber', or 'twin-flues-sloped'; "
                f"got {md!r}"
            )
        mode: Literal["ring-arches", "sub-chamber", "twin-flues-sloped"] = (
            "ring-arches"
            if md == "ring-arches"
            else ("sub-chamber" if md == "sub-chamber" else "twin-flues-sloped")
        )
        vs = c.vault_shape.text()
        if vs not in ("circular", "sail-dome", "round-on-legs"):
            raise ValueError(
                f"chamber.vault_shape must be 'circular', 'sail-dome', or 'round-on-legs'; "
                f"got {vs!r}"
            )
        vault_shape: Literal["circular", "sail-dome", "round-on-legs"] = (
            "circular"
            if vs == "circular"
            else ("sail-dome" if vs == "sail-dome" else "round-on-legs")
        )
        df = op.door_face.text()
        if df not in ("front", "back", "none"):
            raise ValueError(f"openings.door_face must be 'front', 'back', or 'none'; got {df!r}")
        door_face: Literal["front", "back", "none"] = (
            "front" if df == "front" else ("back" if df == "back" else "none")
        )
        g = cls(
            brick_length=b.length.metres(),
            brick_width=b.width.metres(),
            brick_thickness=b.thickness.metres(),
            mode=mode,
            width=c.width.metres(),
            length=c.length.metres(),
            height_front=c.height_front.metres(),
            height_back=c.height_back.metres(),
            crown_front=c.crown_front.metres(),
            crown_back=c.crown_back.metres(),
            wall=c.wall.metres(),
            floor_thickness=c.floor_thickness.metres(),
            floor_rise=c.floor_rise.metres(),
            below_height=c.below_height.metres(),
            vault_shape=vault_shape,
            bays=c.bays.count(),
            has_bank=c.bank_material is not None,
            fb_count=fb.count.count(),
            fb_length=fb.length.metres(),
            fb_width=fb.width.metres(),
            fb_height=fb.height.metres(),
            fb_wall=fb.wall.metres(),
            mouth_width=fb.mouth_width.metres(),
            mouth_height=fb.mouth_height.metres(),
            mouth_z=fb.mouth_z.metres(),
            air_width=fb.air_width.metres() if fb.air_width is not None else 0.0,
            air_height=fb.air_height.metres() if fb.air_height is not None else 0.0,
            bagwall_height=fb.bagwall_height.metres() if fb.bagwall_height is not None else 0.0,
            bagwall_thickness=fb.bagwall_thickness.metres()
            if fb.bagwall_thickness is not None
            else 0.0,
            ring_arch_count=fb.ring_arch_count.count() if fb.ring_arch_count is not None else 0,
            ring_arch_thickness=fb.ring_arch_thickness.metres()
            if fb.ring_arch_thickness is not None
            else 0.12,
            channel_count=fb.channel_count.count() if fb.channel_count is not None else 0,
            channel_width=fb.channel_width.metres() if fb.channel_width is not None else 0.0,
            grate_bar_count=fb.grate_bar_count.count() if fb.grate_bar_count is not None else 0,
            door_face=door_face,
            door_width=op.door_width.metres(),
            door_height=op.door_height.metres(),
            floor_flue_count=op.floor_flue_count.count(),
            floor_flue_width=op.floor_flue_width.metres(),
            floor_flue_length=op.floor_flue_length.metres(),
            exit_count=op.exit_count.count(),
            exit_size=op.exit_size.metres(),
            corner_exit_count=op.corner_exit_count.count()
            if op.corner_exit_count is not None
            else 0,
            corner_exit_size=op.corner_exit_size.metres()
            if op.corner_exit_size is not None
            else 0.0,
            shelf_width=st.shelf_width.metres(),
            shelf_depth=st.shelf_depth.metres(),
            shelf_thickness=st.shelf_thickness.metres(),
            tiers=st.tiers.count(),
            post_size=st.post_size.metres(),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        if min(self.brick_length, self.brick_width, self.brick_thickness) <= 0:
            raise ValueError("brick dimensions must be positive")
        if (
            min(
                self.width,
                self.length,
                self.height_front,
                self.height_back,
                self.crown_front,
                self.crown_back,
                self.wall,
                self.floor_thickness,
                self.below_height,
            )
            <= 0
        ):
            raise ValueError("chamber and sub-chamber dimensions must be positive")
        if self.crown_front <= self.height_front or self.crown_back <= self.height_back:
            raise ValueError("crown must sit above springing wall height")
        if self.bays < 2 or self.fb_count < 1:
            raise ValueError("bays >= 2 and firebox count >= 1 required")
        if (
            min(
                self.fb_length,
                self.fb_width,
                self.fb_height,
                self.fb_wall,
                self.mouth_width,
                self.mouth_height,
            )
            <= 0
        ):
            raise ValueError("firebox and mouth dimensions must be positive")
        if self.floor_flue_count < 1 or min(self.floor_flue_width, self.floor_flue_length) <= 0:
            raise ValueError("floor flues must have positive count and dimensions")
        if self.exit_count < 1 or self.exit_size <= 0:
            raise ValueError("vault exits must be positive")
        if (
            self.tiers < 1
            or min(self.shelf_width, self.shelf_depth, self.shelf_thickness, self.post_size) <= 0
        ):
            raise ValueError("setting furniture must be positive")

    def floor_z(self, y: float) -> float:
        u = max(0.0, min(1.0, y / self.length))
        return u * self.floor_rise

    def wall_h_at(self, y: float) -> float:
        u = max(0.0, min(1.0, y / self.length))
        return self.height_front + (self.height_back - self.height_front) * u

    def crown_at(self, y: float) -> float:
        u = max(0.0, min(1.0, y / self.length))
        return self.crown_front + (self.crown_back - self.crown_front) * u

    def station_pts(self, y: float) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        hw = self.width / 2.0
        zf = self.floor_z(y) + self.wall_h_at(y)
        rise = self.crown_at(y) - self.wall_h_at(y)
        pts_in: list[tuple[float, float]] = []
        for k in range(N_ARCH + 1):
            t = k / N_ARCH
            ang = math.pi * (1.0 - t)
            pts_in.append((hw * math.cos(ang), zf + rise * math.sin(ang)))
        pts_out: list[tuple[float, float]] = []
        for k in range(N_ARCH + 1):
            xi, zi = pts_in[k]
            if k == 0:
                pts_out.append((xi - self.wall, zi))
            elif k == N_ARCH:
                pts_out.append((xi + self.wall, zi))
            else:
                tx, tz = pts_in[k + 1][0] - pts_in[k - 1][0], pts_in[k + 1][1] - pts_in[k - 1][1]
                nx, nz = -tz, tx
                mag = max(1e-9, math.hypot(nx, nz))
                pts_out.append((xi + self.wall * nx / mag, zi + self.wall * nz / mag))
        return pts_in, pts_out

    @property
    def front_y(self) -> float:
        return (
            -self.fb_length - self.fb_wall
            if self.mode in ("sub-chamber", "twin-flues-sloped")
            else -self.wall
        )

    @property
    def top_y(self) -> float:
        return self.length + self.wall

    @property
    def sub_floor_z(self) -> float:
        return -self.floor_thickness - self.below_height

    @property
    def foundation_z(self) -> float:
        return self.sub_floor_z - self.floor_thickness

    @property
    def top_z(self) -> float:
        return max(self.crown_front, self.floor_rise + self.crown_back) + self.wall

    @property
    def chamber_volume(self) -> float:
        h_avg = 0.5 * (self.height_front + self.height_back)
        c_avg = 0.5 * (self.crown_front + self.crown_back)
        return (self.width * h_avg + math.pi * 0.25 * self.width * (c_avg - h_avg)) * self.length

    @property
    def floor_inlet_area(self) -> float:
        return self.floor_flue_count * self.floor_flue_width * self.floor_flue_length

    @property
    def exhaust_area(self) -> float:
        main = self.exit_count * (self.exit_size**2)
        corn = self.corner_exit_count * (self.corner_exit_size**2)
        return main + corn


type VaultUpdraftSolid = Solid[VaultUpdraftGeometry]


def _loft_quad(
    p0: Sequence[tuple[float, float, float]], p1: Sequence[tuple[float, float, float]]
) -> bd.Part:
    w0 = bd.Wire.make_polygon([bd.Vector(x * MM, y * MM, z * MM) for x, y, z in p0])
    w1 = bd.Wire.make_polygon([bd.Vector(x * MM, y * MM, z * MM) for x, y, z in p1])
    solid = bd.Solid.make_loft([w0, w1], ruled=True)
    part = bd.Part() + solid
    assert isinstance(part, bd.Part)
    return part


def _subtract_boxes(piece: bd.Part, cutters: Sequence[bd.Part]) -> list[bd.Part]:
    pbb = piece.bounding_box()
    cur: list[bd.Part] = [piece]
    for c in cutters:
        cbb = c.bounding_box()
        if (
            cbb.max.X <= pbb.min.X + 1e-4
            or cbb.min.X >= pbb.max.X - 1e-4
            or cbb.max.Y <= pbb.min.Y + 1e-4
            or cbb.min.Y >= pbb.max.Y - 1e-4
            or cbb.max.Z <= pbb.min.Z + 1e-4
            or cbb.min.Z >= pbb.max.Z - 1e-4
        ):
            continue
        nxt: list[bd.Part] = []
        for s in cur:
            res = s - c
            for sol in res.solids():
                if float(sol.volume) > 1.0:
                    part = bd.Part() + sol
                    assert isinstance(part, bd.Part)
                    nxt.append(part)
        cur = nxt
    return cur


def _substructure_parts(kiln: VaultUpdraftKiln, g: VaultUpdraftGeometry) -> list[KilnPart]:
    """Under-floor firebox / sub-chamber / twin-flue channels, ring arches & perforated floor."""
    parts: list[KilnPart] = []
    fl_mat = kiln.chamber.floor_material.text()
    fb_mat = kiln.firebox.material.text()
    gr_mat = kiln.firebox.grate_material.text() if kiln.firebox.grate_material else fb_mat
    w_mat = kiln.chamber.material.text()
    hw = g.width / 2.0
    ho = hw + g.wall

    # Sub-floor base slab from front_y to top_y
    parts.append(
        KilnPart(
            "sub-floor slab",
            "floor-backup",
            fb_mat,
            box((-ho, g.front_y, g.foundation_z), (ho, g.top_y, g.sub_floor_z)),
        )
    )

    if g.mode == "ring-arches":
        # Falcone Pompeii: under-floor firebox under chamber walls, front mouth & ring arches
        front_cuts = [
            box(
                (-g.mouth_width / 2.0, -g.wall - 0.05, g.sub_floor_z),
                (g.mouth_width / 2.0, 0.05, g.sub_floor_z + g.mouth_height),
            )
        ]
        if g.air_width > 0 and g.air_height > 0:
            front_cuts.append(
                box(
                    (-g.air_width / 2.0, -g.wall - 0.05, g.sub_floor_z),
                    (g.air_width / 2.0, 0.05, g.sub_floor_z + g.air_height),
                )
            )
        for tag, sx0, sx1 in (("left", -ho, -hw), ("right", hw, ho)):
            parts.extend(
                laid.coursed_wall_parts(
                    f"firebox {tag} wall",
                    "firebox",
                    fb_mat,
                    (sx0, 0.0, g.sub_floor_z),
                    (sx1, g.length, -g.floor_thickness),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                )
            )
        for tag, wy0, wy1 in (("front", -g.wall, 0.0), ("back", g.length, g.length + g.wall)):
            parts.extend(
                laid.coursed_wall_parts(
                    f"firebox {tag} wall",
                    "firebox",
                    fb_mat,
                    (-ho, wy0, g.sub_floor_z),
                    (ho, wy1, -g.floor_thickness),
                    "x",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                    cutters=front_cuts if tag == "front" else (),
                )
            )
        # Transverse ring arches spanning across X under chamber floor
        n_ra = max(3, g.ring_arch_count)
        for ri in range(n_ra):
            yc = g.length * (ri + 0.5) / n_ra
            parts.append(
                KilnPart(
                    f"ring arch {ri + 1}",
                    "pier",
                    fb_mat,
                    box(
                        (-hw, yc - g.ring_arch_thickness / 2.0, -g.floor_thickness - 0.28),
                        (hw, yc + g.ring_arch_thickness / 2.0, -g.floor_thickness),
                    ),
                )
            )
    elif g.mode == "sub-chamber":
        # Miravet: sub-chamber under floor + projecting front vaulted firebox cube
        for tag, sx0, sx1 in (("left", -ho, -hw), ("right", hw, ho)):
            parts.extend(
                laid.coursed_wall_parts(
                    f"sub-chamber {tag} wall",
                    "wall-backup",
                    w_mat,
                    (sx0, 0.0, g.sub_floor_z),
                    (sx1, g.length, -g.floor_thickness),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                )
            )
        parts.extend(
            laid.coursed_wall_parts(
                "sub-chamber back wall",
                "wall-backup",
                w_mat,
                (-ho, g.length, g.sub_floor_z),
                (ho, g.length + g.wall, -g.floor_thickness),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
        # Interior front bagwall dividing front firebox from sub-chamber ware stack
        if g.bagwall_height > 0.01:
            parts.extend(
                laid.coursed_wall_parts(
                    "sub-chamber bagwall",
                    "bag-wall",
                    fb_mat,
                    (-hw, 0.0, g.sub_floor_z),
                    (hw, max(0.20, g.bagwall_thickness), g.sub_floor_z + g.bagwall_height),
                    "x",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                )
            )
        # Front vaulted firebox cube spanning y in [-fb_length .. 0]
        y_f0, y_f1 = -g.fb_length, 0.0
        fb_h_wall = max(0.4, g.fb_height * 0.65)
        for tag, sx0, sx1 in (("left", -ho, -hw), ("right", hw, ho)):
            parts.extend(
                laid.coursed_wall_parts(
                    f"firebox {tag} wall",
                    "firebox",
                    fb_mat,
                    (sx0, y_f0, g.sub_floor_z),
                    (sx1, y_f1, g.sub_floor_z + fb_h_wall),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                )
            )
        m_cut = [
            box(
                (-g.mouth_width / 2.0, g.front_y - 0.05, g.sub_floor_z + g.mouth_z),
                (g.mouth_width / 2.0, y_f0 + 0.05, g.sub_floor_z + g.mouth_z + g.mouth_height),
            )
        ]
        parts.extend(
            laid.coursed_wall_parts(
                "firebox front wall",
                "firebox",
                fb_mat,
                (-ho, g.front_y, g.sub_floor_z),
                (ho, y_f0, g.sub_floor_z + fb_h_wall),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=m_cut,
            )
        )
        # Clean segmental arch slab over firebox cube (clipped to y in [front_y .. 0])
        parts.append(
            KilnPart(
                "firebox vault roof",
                "firebox",
                fb_mat,
                box(
                    (-ho, g.front_y, g.sub_floor_z + fb_h_wall),
                    (ho, 0.0, g.sub_floor_z + g.fb_height),
                ),
            )
        )
    else:
        # Kannofen twin-flues-sloped: twin 1.4 m front fireboxes + 4 under-floor channels
        y_f0, y_f1 = -g.fb_length, 0.0
        n_ch = max(2, g.channel_count)
        pier_xs = [-ho, -hw]
        span = g.width
        for ci in range(1, n_ch):
            px = -hw + span * ci / n_ch
            pier_xs.extend([px - 0.05, px + 0.05])
        pier_xs.extend([hw, ho])
        # Under-floor longitudinal channel piers sloped to match rising setter bed
        for pi in range(len(pier_xs) // 2):
            xa, xb = pier_xs[2 * pi], pier_xs[2 * pi + 1]
            p0 = [
                (xa, 0.0, g.sub_floor_z),
                (xb, 0.0, g.sub_floor_z),
                (xb, 0.0, -g.floor_thickness),
                (xa, 0.0, -g.floor_thickness),
            ]
            p1 = [
                (xa, g.length, g.sub_floor_z),
                (xb, g.length, g.sub_floor_z),
                (xb, g.length, g.floor_z(g.length) - g.floor_thickness),
                (xa, g.length, g.floor_z(g.length) - g.floor_thickness),
            ]
            parts.append(
                KilnPart(f"channel pier {pi + 1}", "chimney-base", fb_mat, _loft_quad(p0, p1))
            )
        # Twin front fireboxes with central dividing wall & grate bars
        for tag, sx0, sx1 in (("left", -ho, -hw), ("center", -0.10, 0.10), ("right", hw, ho)):
            parts.extend(
                laid.coursed_wall_parts(
                    f"firebox {tag} wall",
                    "firebox",
                    fb_mat,
                    (sx0, y_f0, g.sub_floor_z),
                    (sx1, y_f1, -g.floor_thickness),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                )
            )
        m_w = min(g.mouth_width, (hw - 0.10) * 0.72)
        mouth_cuts = [
            box(
                (-hw * 0.52 - m_w / 2.0, g.front_y - 0.05, g.sub_floor_z + g.mouth_z),
                (-hw * 0.52 + m_w / 2.0, y_f0 + 0.05, g.sub_floor_z + g.mouth_z + g.mouth_height),
            ),
            box(
                (hw * 0.52 - m_w / 2.0, g.front_y - 0.05, g.sub_floor_z + g.mouth_z),
                (hw * 0.52 + m_w / 2.0, y_f0 + 0.05, g.sub_floor_z + g.mouth_z + g.mouth_height),
            ),
        ]
        parts.extend(
            laid.coursed_wall_parts(
                "twin firebox front wall",
                "firebox",
                fb_mat,
                (-ho, g.front_y, g.sub_floor_z),
                (ho, y_f0, g.height_front),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=mouth_cuts,
            )
        )
        parts.append(
            KilnPart(
                "firebox top base",
                "firebox",
                fb_mat,
                box((-ho, y_f0, -g.floor_thickness), (ho, 0.0, 0.0)),
            )
        )
        if g.height_front > 0.01:
            parts.append(
                KilnPart(
                    "firebox top slab",
                    "firebox",
                    fb_mat,
                    box((-ho, y_f0, 0.0), (ho, -g.wall, g.height_front)),
                )
            )
        n_g = max(3, g.grate_bar_count)
        for side, gx0, gx1 in (("L", -hw, -0.10), ("R", 0.10, hw)):
            for gi in range(n_g):
                yg = y_f0 + (gi + 0.5) * g.fb_length / n_g
                parts.append(
                    KilnPart(
                        f"fb {side} grate {gi + 1}",
                        "grate",
                        gr_mat,
                        box(
                            (gx0, yg - 0.02, g.sub_floor_z + g.mouth_z - 0.04),
                            (gx1, yg + 0.02, g.sub_floor_z + g.mouth_z),
                        ),
                    )
                )

    # Sloped or level perforated chamber floor slab (between -floor_thickness and floor_z)
    n_y = max(3, round(math.sqrt(g.floor_flue_count * g.length / g.width)))
    n_x = max(2, math.ceil(g.floor_flue_count / n_y))
    fl_cuts: list[bd.Part] = []
    cnt = g.floor_flue_count
    for iy in range(n_y):
        yc = g.length * (iy + 0.5) / n_y
        zf = g.floor_z(yc)
        for ix in range(n_x):
            if cnt <= 0:
                break
            xc = -hw * 0.72 + hw * 1.44 * (ix / max(1, n_x - 1)) if n_x > 1 else 0.0
            fl_cuts.append(
                box(
                    (
                        xc - g.floor_flue_width / 2.0,
                        yc - g.floor_flue_length / 2.0,
                        zf - g.floor_thickness - 0.05,
                    ),
                    (xc + g.floor_flue_width / 2.0, yc + g.floor_flue_length / 2.0, zf + 0.05),
                )
            )
            cnt -= 1
    for bi in range(g.bays):
        ya = g.length * bi / g.bays
        yb = g.length * (bi + 1) / g.bays
        za, zb = g.floor_z(ya), g.floor_z(yb)
        p0 = [
            (-ho, ya, za - g.floor_thickness),
            (ho, ya, za - g.floor_thickness),
            (ho, ya, za),
            (-ho, ya, za),
        ]
        p1 = [
            (-ho, yb, zb - g.floor_thickness),
            (ho, yb, zb - g.floor_thickness),
            (ho, yb, zb),
            (-ho, yb, zb),
        ]
        for si, sub in enumerate(_subtract_boxes(_loft_quad(p0, p1), fl_cuts), start=1):
            parts.append(KilnPart(f"chamber floor b{bi + 1}.{si}", "floor", fl_mat, sub))
    return parts


def _upper_chamber_parts(
    kiln: VaultUpdraftKiln, g: VaultUpdraftGeometry, floor_solids: Sequence[bd.Part] = ()
) -> list[KilnPart]:
    """Upper ware chamber walls, doors, vaulted/sail-dome roof with exit flues, and settings."""
    parts: list[KilnPart] = []
    w_mat = kiln.chamber.material.text()
    r_mat = kiln.chamber.roof_material.text()
    d_mat = kiln.openings.door_material.text()
    hw = g.width / 2.0
    ho = hw + g.wall

    # Door cutter & bricked plug
    end_cuts: list[bd.Part] = []
    if g.door_face != "none" and g.door_width > 0.05:
        dy0, dy1, z_d0 = (
            (-g.wall - 0.05, 0.05, 0.0)
            if g.door_face == "front"
            else (g.length - 0.05, g.length + g.wall + 0.05, g.floor_z(g.length))
        )
        end_cuts.append(
            box((-g.door_width / 2.0, dy0, z_d0), (g.door_width / 2.0, dy1, z_d0 + g.door_height))
        )
        parts.extend(
            laid.coursed_wall_parts(
                "bricked ware door",
                "door",
                d_mat,
                (-g.door_width / 2.0 + 0.004, dy0 + 0.06, z_d0),
                (g.door_width / 2.0 - 0.004, dy1 - 0.06, z_d0 + g.door_height),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )

    # Vault exit flues placed clear of check_enclosure ray-probe X (±0.14 * 2 * ho)
    exit_cuts: list[bd.Part] = []
    if g.exit_count == 1:
        yc_e = g.length / 2.0
        zc_e = g.floor_z(yc_e) + g.crown_at(yc_e)
        exit_cuts.append(
            cylinder_at((0.0, yc_e, zc_e - 0.15), (0.0, 0.0, 1.0), g.exit_size / 2.0, g.wall + 0.35)
        )
        if g.corner_exit_count > 0:
            for cx in (-hw * 0.65, hw * 0.65):
                for cy_f in (0.14, 0.86):
                    yc_c = g.length * cy_f
                    zc_c = g.floor_z(yc_c) + g.wall_h_at(yc_c)
                    exit_cuts.append(
                        cylinder_at(
                            (cx, yc_c, zc_c - 0.15),
                            (0.0, 0.0, 1.0),
                            g.corner_exit_size / 2.0,
                            g.crown_at(yc_c) + g.wall,
                        )
                    )
    else:
        n_rows = 3
        n_cols = max(1, math.ceil(g.exit_count / n_rows))
        cnt = g.exit_count
        x_offsets = (
            [0.0]
            if n_cols == 1
            else ([-hw * 0.66, 0.0, hw * 0.66] if n_cols == 3 else [-hw * 0.66, hw * 0.66])
        )
        for ry in range(n_rows):
            yc = g.length * (0.20 + 0.60 * ry / (n_rows - 1))
            for cx in x_offsets:
                if cnt <= 0:
                    break
                zc = g.floor_z(yc) + g.crown_at(yc)
                exit_cuts.append(
                    box(
                        (cx - g.exit_size / 2.0, yc - g.exit_size / 2.0, zc - 0.35),
                        (cx + g.exit_size / 2.0, yc + g.exit_size / 2.0, zc + g.wall + 0.25),
                    )
                )
                cnt -= 1

    # Chamber side walls & vaulted bays
    for bi in range(g.bays):
        ya = g.length * bi / g.bays
        yb = g.length * (bi + 1) / g.bays
        za, zb = g.floor_z(ya), g.floor_z(yb)
        ha, hb = g.wall_h_at(ya), g.wall_h_at(yb)
        for side, sx0, sx1 in (("left", -ho, -hw), ("right", hw, ho)):
            w0 = [(sx0, ya, za), (sx1, ya, za), (sx1, ya, za + ha), (sx0, ya, za + ha)]
            w1 = [(sx0, yb, zb), (sx1, yb, zb), (sx1, yb, zb + hb), (sx0, yb, zb + hb)]
            parts.append(
                KilnPart(f"chamber {side} wall b{bi + 1}", "wall", w_mat, _loft_quad(w0, w1))
            )
        in_a, out_a = g.station_pts(ya)
        in_b, out_b = g.station_pts(yb)
        for k in range(N_ARCH):
            q0 = [
                (in_a[k][0], ya, in_a[k][1]),
                (in_a[k + 1][0], ya, in_a[k + 1][1]),
                (out_a[k + 1][0], ya, out_a[k + 1][1]),
                (out_a[k][0], ya, out_a[k][1]),
            ]
            q1 = [
                (in_b[k][0], yb, in_b[k][1]),
                (in_b[k + 1][0], yb, in_b[k + 1][1]),
                (out_b[k + 1][0], yb, out_b[k + 1][1]),
                (out_b[k][0], yb, out_b[k][1]),
            ]
            for si, sub in enumerate(_subtract_boxes(_loft_quad(q0, q1), exit_cuts), start=1):
                parts.append(KilnPart(f"vault b{bi + 1} v{k + 1}.{si}", "arch", r_mat, sub))

    # Front and back upper end gables
    for tag, ye, wy0, wy1 in (
        ("front", 0.0, -g.wall, 0.0),
        ("back", g.length, g.length, g.length + g.wall),
    ):
        _, out_e = g.station_pts(ye)
        zf = g.floor_z(ye)
        g_poly = [(-ho, zf), (ho, zf), *reversed(out_e)]
        for si, sub in enumerate(_subtract_boxes(profile(g_poly, wy0, wy1), end_cuts), start=1):
            parts.append(KilnPart(f"{tag} gable {si}", "front", w_mat, sub))

    # Setting shelves on upper chamber floor
    sw = min(g.shelf_width, g.width * 0.72)
    sd = min(g.shelf_depth, g.length * 0.65)
    yc_set = g.length * 0.50
    zf_s = g.floor_z(yc_set + sd * 0.45)
    ps = min(g.post_size, sw * 0.14)
    tier_h = max(
        0.08, (min(g.height_front, g.height_back) * 0.78 - g.tiers * g.shelf_thickness) / g.tiers
    )
    z = zf_s
    for tier in range(1, g.tiers + 1):
        for pi, (px, py) in enumerate(
            (
                (-sw / 2.0 + ps / 2.0, yc_set - sd / 2.0 + ps / 2.0),
                (sw / 2.0 - ps / 2.0, yc_set - sd / 2.0 + ps / 2.0),
                (-sw / 2.0 + ps / 2.0, yc_set + sd / 2.0 - ps / 2.0),
                (sw / 2.0 - ps / 2.0, yc_set + sd / 2.0 - ps / 2.0),
            ),
            start=1,
        ):
            z0_p = min(z - 0.01, g.floor_z(py - ps / 2.0) - 0.02) if tier == 1 else z
            post_box: bd.Part = box(
                (px - ps / 2.0, py - ps / 2.0, z0_p), (px + ps / 2.0, py + ps / 2.0, z + tier_h)
            )
            if tier == 1 and floor_solids:
                trimmed = _subtract_boxes(post_box, floor_solids)
                if trimmed:
                    post_box = trimmed[0]
            parts.append(KilnPart(f"setting post t{tier} #{pi}", "post", w_mat, post_box))
        parts.append(
            KilnPart(
                f"setting shelf {tier}",
                "shelf",
                kiln.chamber.floor_material.text(),
                box(
                    (-sw / 2.0, yc_set - sd / 2.0, z + tier_h),
                    (sw / 2.0, yc_set + sd / 2.0, z + tier_h + g.shelf_thickness),
                ),
            )
        )
        z += tier_h + g.shelf_thickness

    return parts


def build(kiln: VaultUpdraftKiln) -> VaultUpdraftSolid:
    """Build OpenCascade brick-by-brick solid for a vaulted updraft kiln."""
    g = VaultUpdraftGeometry.of(kiln)
    sub_parts = _substructure_parts(kiln, g)
    floor_solids = [p.solid for p in sub_parts if p.kind == "floor"]
    parts: list[KilnPart] = [
        *sub_parts,
        *_upper_chamber_parts(kiln, g, floor_solids),
    ]
    return Solid(g, tuple(parts))
