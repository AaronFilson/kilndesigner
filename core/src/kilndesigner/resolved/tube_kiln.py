"""Brick-by-brick OpenCascade models for tube, anagama, groundhog & tunnel kilns (Wave 3)."""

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


class TubeChamber(Strict):
    length: Value
    width_front: Value
    width_back: Value
    wall_height: Value
    crown_front: Value
    crown_back: Value
    wall: Value
    floor_thickness: Value
    slope: Value
    vault_shape: Value
    bays: Value
    material: Value
    floor_material: Value
    width_mid: Value | None = None
    mid_frac: Value | None = None
    taper_start_frac: Value | None = None
    crown_mid: Value | None = None
    step_frac: Value | None = None
    step_rise: Value | None = None
    bank_material: Value | None = None


class TubeFirebox(Strict):
    mode: Value
    length: Value
    width: Value
    wall: Value
    material: Value
    below_grate: Value | None = None
    above_grate: Value | None = None
    grate_bar_width: Value | None = None
    grate_bar_thickness: Value | None = None
    grate_pitch: Value | None = None
    grate_material: Value | None = None
    air_count: Value | None = None
    air_width: Value | None = None
    air_height: Value | None = None
    stoke_count: Value | None = None
    stoke_width: Value | None = None
    stoke_height: Value | None = None
    stoke_z: Value | None = None
    bagwall_height: Value | None = None
    bagwall_thickness: Value | None = None
    inlet_count: Value | None = None
    inlet_width: Value | None = None
    inlet_height: Value | None = None
    fb2_width: Value | None = None
    fb2_door_width: Value | None = None
    fb2_door_height: Value | None = None
    fb2_stoke_width: Value | None = None
    fb2_stoke_height: Value | None = None


class TubeBaffles(Strict):
    count: Value
    flue_count: Value
    flue_width: Value
    flue_height: Value
    thickness: Value
    material: Value
    first_frac: Value | None = None


class TubeOpenings(Strict):
    door_material: Value
    plug_material: Value
    front_door_width: Value | None = None
    front_door_height: Value | None = None
    side_door_count: Value | None = None
    side_door_width: Value | None = None
    side_door_height: Value | None = None
    side_door_side: Value | None = None
    side_stoke_count: Value | None = None
    side_stoke_width: Value | None = None
    side_stoke_height: Value | None = None
    side_stoke_rows: Value | None = None


class TubeChimney(Strict):
    mode: Value
    width: Value
    depth: Value
    height: Value
    wall: Value
    damper_thickness: Value
    material: Value
    damper_material: Value
    width_right: Value | None = None
    throat_length: Value | None = None
    throat_width: Value | None = None
    throat_height: Value | None = None
    hole_count: Value | None = None


class TubeSetting(Strict):
    shelf_width: Value
    shelf_depth: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value


class TubeShell(Strict):
    brick_emissivity: Value


class TubePrinted(Strict):
    chamber_length: Value | None = None
    chamber_width: Value | None = None
    crown_height: Value | None = None
    chimney_height: Value | None = None
    slope_deg: Value | None = None


class TubeKiln(Resolved):
    """Sloping or horizontal tube, anagama, groundhog, or tunnel wood kiln."""

    kind: Literal["tube-kiln"]
    brick: BrickModule
    chamber: TubeChamber
    firebox: TubeFirebox
    openings: TubeOpenings
    chimney: TubeChimney
    setting: TubeSetting
    fire: WoodFire
    shell: TubeShell
    load: Load
    site: Site
    rating: Rating
    baffles: TubeBaffles | None = None
    printed: TubePrinted = Field(default_factory=TubePrinted)


@dataclass(frozen=True)
class TubeKilnGeometry:
    brick_length: float
    brick_width: float
    brick_thickness: float
    length: float
    width_front: float
    width_mid: float
    width_back: float
    mid_frac: float
    taper_start_frac: float
    wall_height: float
    crown_front: float
    crown_mid: float
    crown_back: float
    wall: float
    floor_thickness: float
    slope_deg: float
    vault_shape: Literal["circular", "pointed", "teardrop"]
    bays: int
    step_frac: float
    step_rise: float
    has_bank: bool
    fb_mode: Literal["pit-inside", "mouth-front", "dogi-front"]
    fb_length: float
    fb_width: float
    fb_wall: float
    below_grate: float
    above_grate: float
    grate_bar_width: float
    grate_bar_thickness: float
    grate_pitch: float
    air_count: int
    air_width: float
    air_height: float
    stoke_count: int
    stoke_width: float
    stoke_height: float
    stoke_z: float
    bagwall_height: float
    bagwall_thickness: float
    inlet_count: int
    inlet_width: float
    inlet_height: float
    fb2_width: float
    fb2_door_width: float
    fb2_door_height: float
    fb2_stoke_width: float
    fb2_stoke_height: float
    baffle_count: int
    baffle_flue_count: int
    baffle_flue_width: float
    baffle_flue_height: float
    baffle_thickness: float
    baffle_first_frac: float | None
    front_door_width: float
    front_door_height: float
    side_door_count: int
    side_door_width: float
    side_door_height: float
    side_door_side: Literal["right", "left", "both"]
    side_stoke_count: int
    side_stoke_width: float
    side_stoke_height: float
    side_stoke_rows: int
    chimney_mode: Literal["rear-stack", "hill-flue", "end-holes", "twin"]
    chimney_width: float
    chimney_width_right: float
    chimney_depth: float
    chimney_height: float
    chimney_wall: float
    damper_thickness: float
    throat_length: float
    throat_width: float
    throat_height: float
    end_hole_count: int
    shelf_width: float
    shelf_depth: float
    shelf_thickness: float
    tiers: int
    post_size: float

    @classmethod
    def of(cls, kiln: TubeKiln) -> TubeKilnGeometry:
        b, c, fb, op, ch, st = (
            kiln.brick,
            kiln.chamber,
            kiln.firebox,
            kiln.openings,
            kiln.chimney,
            kiln.setting,
        )
        vs = c.vault_shape.text()
        if vs not in ("circular", "pointed", "teardrop"):
            raise ValueError(
                f"chamber.vault_shape must be 'circular', 'pointed', or 'teardrop'; got {vs!r}"
            )
        vault_shape: Literal["circular", "pointed", "teardrop"] = (
            "circular" if vs == "circular" else ("pointed" if vs == "pointed" else "teardrop")
        )
        fm = fb.mode.text()
        if fm not in ("pit-inside", "mouth-front", "dogi-front"):
            raise ValueError(
                f"firebox.mode must be 'pit-inside', 'mouth-front', or 'dogi-front'; got {fm!r}"
            )
        fb_mode: Literal["pit-inside", "mouth-front", "dogi-front"] = (
            "pit-inside"
            if fm == "pit-inside"
            else ("mouth-front" if fm == "mouth-front" else "dogi-front")
        )
        cm = ch.mode.text()
        if cm not in ("rear-stack", "hill-flue", "end-holes", "twin"):
            raise ValueError(
                "chimney.mode must be 'rear-stack', 'hill-flue', 'end-holes', or 'twin'; "
                f"got {cm!r}"
            )
        chimney_mode: Literal["rear-stack", "hill-flue", "end-holes", "twin"] = (
            "rear-stack"
            if cm == "rear-stack"
            else (
                "hill-flue" if cm == "hill-flue" else ("end-holes" if cm == "end-holes" else "twin")
            )
        )
        sd_side = op.side_door_side.text() if op.side_door_side is not None else "right"
        if sd_side not in ("right", "left", "both"):
            raise ValueError(
                f"openings.side_door_side must be 'right', 'left', or 'both'; got {sd_side!r}"
            )
        side_door_side: Literal["right", "left", "both"] = (
            "right" if sd_side == "right" else ("left" if sd_side == "left" else "both")
        )

        wf = c.width_front.metres()
        wm = c.width_mid.metres() if c.width_mid is not None else wf
        cf = c.crown_front.metres()
        c_mid = c.crown_mid.metres() if c.crown_mid is not None else cf
        mf = c.mid_frac.number() if c.mid_frac is not None else 0.5
        ts = c.taper_start_frac.number() if c.taper_start_frac is not None else mf

        bf = kiln.baffles
        g = cls(
            brick_length=b.length.metres(),
            brick_width=b.width.metres(),
            brick_thickness=b.thickness.metres(),
            length=c.length.metres(),
            width_front=wf,
            width_mid=wm,
            width_back=c.width_back.metres(),
            mid_frac=mf,
            taper_start_frac=ts,
            wall_height=c.wall_height.metres(),
            crown_front=cf,
            crown_mid=c_mid,
            crown_back=c.crown_back.metres(),
            wall=c.wall.metres(),
            floor_thickness=c.floor_thickness.metres(),
            slope_deg=c.slope.number(),
            vault_shape=vault_shape,
            bays=c.bays.count(),
            step_frac=c.step_frac.number() if c.step_frac is not None else 1.0,
            step_rise=c.step_rise.metres() if c.step_rise is not None else 0.0,
            has_bank=c.bank_material is not None,
            fb_mode=fb_mode,
            fb_length=fb.length.metres(),
            fb_width=fb.width.metres(),
            fb_wall=fb.wall.metres(),
            below_grate=fb.below_grate.metres() if fb.below_grate is not None else 0.0,
            above_grate=fb.above_grate.metres() if fb.above_grate is not None else 0.0,
            grate_bar_width=fb.grate_bar_width.metres() if fb.grate_bar_width is not None else 0.05,
            grate_bar_thickness=(
                fb.grate_bar_thickness.metres() if fb.grate_bar_thickness is not None else 0.05
            ),
            grate_pitch=fb.grate_pitch.metres() if fb.grate_pitch is not None else 0.10,
            air_count=fb.air_count.count() if fb.air_count is not None else 0,
            air_width=fb.air_width.metres() if fb.air_width is not None else 0.0,
            air_height=fb.air_height.metres() if fb.air_height is not None else 0.0,
            stoke_count=fb.stoke_count.count() if fb.stoke_count is not None else 0,
            stoke_width=fb.stoke_width.metres() if fb.stoke_width is not None else 0.0,
            stoke_height=fb.stoke_height.metres() if fb.stoke_height is not None else 0.0,
            stoke_z=fb.stoke_z.metres() if fb.stoke_z is not None else 0.05,
            bagwall_height=fb.bagwall_height.metres() if fb.bagwall_height is not None else 0.0,
            bagwall_thickness=(
                fb.bagwall_thickness.metres() if fb.bagwall_thickness is not None else 0.0
            ),
            inlet_count=fb.inlet_count.count() if fb.inlet_count is not None else 0,
            inlet_width=fb.inlet_width.metres() if fb.inlet_width is not None else 0.0,
            inlet_height=fb.inlet_height.metres() if fb.inlet_height is not None else 0.0,
            fb2_width=fb.fb2_width.metres() if fb.fb2_width is not None else 0.0,
            fb2_door_width=fb.fb2_door_width.metres() if fb.fb2_door_width is not None else 0.0,
            fb2_door_height=fb.fb2_door_height.metres() if fb.fb2_door_height is not None else 0.0,
            fb2_stoke_width=fb.fb2_stoke_width.metres() if fb.fb2_stoke_width is not None else 0.0,
            fb2_stoke_height=(
                fb.fb2_stoke_height.metres() if fb.fb2_stoke_height is not None else 0.0
            ),
            baffle_count=bf.count.count() if bf is not None else 0,
            baffle_flue_count=bf.flue_count.count() if bf is not None else 0,
            baffle_flue_width=bf.flue_width.metres() if bf is not None else 0.0,
            baffle_flue_height=bf.flue_height.metres() if bf is not None else 0.0,
            baffle_thickness=bf.thickness.metres() if bf is not None else 0.0,
            baffle_first_frac=(
                bf.first_frac.number() if (bf is not None and bf.first_frac is not None) else None
            ),
            front_door_width=(
                op.front_door_width.metres() if op.front_door_width is not None else 0.0
            ),
            front_door_height=(
                op.front_door_height.metres() if op.front_door_height is not None else 0.0
            ),
            side_door_count=op.side_door_count.count() if op.side_door_count is not None else 0,
            side_door_width=op.side_door_width.metres() if op.side_door_width is not None else 0.0,
            side_door_height=(
                op.side_door_height.metres() if op.side_door_height is not None else 0.0
            ),
            side_door_side=side_door_side,
            side_stoke_count=(
                op.side_stoke_count.count() if op.side_stoke_count is not None else 0
            ),
            side_stoke_width=(
                op.side_stoke_width.metres() if op.side_stoke_width is not None else 0.0
            ),
            side_stoke_height=(
                op.side_stoke_height.metres() if op.side_stoke_height is not None else 0.0
            ),
            side_stoke_rows=op.side_stoke_rows.count() if op.side_stoke_rows is not None else 1,
            chimney_mode=chimney_mode,
            chimney_width=ch.width.metres(),
            chimney_width_right=(
                ch.width_right.metres() if ch.width_right is not None else ch.width.metres()
            ),
            chimney_depth=ch.depth.metres(),
            chimney_height=ch.height.metres(),
            chimney_wall=ch.wall.metres(),
            damper_thickness=ch.damper_thickness.metres(),
            throat_length=ch.throat_length.metres() if ch.throat_length is not None else 0.25,
            throat_width=ch.throat_width.metres()
            if ch.throat_width is not None
            else c.width_back.metres(),
            throat_height=(
                ch.throat_height.metres() if ch.throat_height is not None else c.crown_back.metres()
            ),
            end_hole_count=ch.hole_count.count() if ch.hole_count is not None else 4,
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
            raise ValueError("brick module dimensions must be positive")
        if (
            min(
                self.length,
                self.width_front,
                self.width_mid,
                self.width_back,
                self.crown_front,
                self.crown_mid,
                self.crown_back,
                self.wall,
                self.floor_thickness,
            )
            <= 0
        ):
            raise ValueError("tube chamber dimensions must be positive")
        if self.wall_height < 0 or self.bays < 3:
            raise ValueError("wall_height >= 0 and bays >= 3 required")
        if not 0.0 <= self.mid_frac <= self.taper_start_frac <= 1.0:
            raise ValueError(
                "station fractions must satisfy 0 <= mid_frac <= taper_start_frac <= 1"
            )
        if not 0.0 <= self.slope_deg <= 45.0:
            raise ValueError("tube slope must lie in 0..45 deg")
        if min(self.fb_length, self.fb_width, self.fb_wall) <= 0:
            raise ValueError("firebox dimensions must be positive")
        if self.fb_mode == "dogi-front" and (
            self.inlet_count < 1 or min(self.inlet_width, self.inlet_height) <= 0
        ):
            raise ValueError("dogi-front firebox requires positive wall-dogi inlet flues")
        if self.baffle_count > 0 and (
            self.baffle_flue_count < 1
            or min(self.baffle_flue_width, self.baffle_flue_height, self.baffle_thickness) <= 0
        ):
            raise ValueError("baffle walls require positive flue and thickness dimensions")
        if (
            min(
                self.chimney_width,
                self.chimney_width_right,
                self.chimney_depth,
                self.chimney_height,
                self.chimney_wall,
                self.damper_thickness,
                self.throat_length,
                self.throat_width,
                self.throat_height,
            )
            <= 0
        ):
            raise ValueError("chimney and throat dimensions must be positive")
        if (
            self.tiers < 1
            or min(self.shelf_width, self.shelf_depth, self.shelf_thickness, self.post_size) <= 0
        ):
            raise ValueError("setting furniture dimensions must be positive")

    def _interp(self, u: float, v0: float, vm: float, v1: float) -> float:
        u = max(0.0, min(1.0, u))
        if u <= self.mid_frac and self.mid_frac > 1e-6:
            return v0 + (vm - v0) * (u / self.mid_frac)
        if u <= self.taper_start_frac:
            return vm
        span = max(1e-6, 1.0 - self.taper_start_frac)
        return vm + (v1 - vm) * ((u - self.taper_start_frac) / span)

    def width_at(self, y: float) -> float:
        return self._interp(y / self.length, self.width_front, self.width_mid, self.width_back)

    def crown_at(self, y: float) -> float:
        return self._interp(y / self.length, self.crown_front, self.crown_mid, self.crown_back)

    def floor_z(self, y: float) -> float:
        u = max(0.0, min(1.0, y / self.length))
        step = self.step_rise if (self.step_rise > 0 and u >= self.step_frac) else 0.0
        return max(0.0, min(self.length, y)) * math.tan(math.radians(self.slope_deg)) + step

    def station_pts(self, y: float) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        """Return `(inner_arch_pts, outer_arch_pts)` across `N_ARCH + 1` stations at `y`."""
        hw = self.width_at(y) / 2.0
        z0 = self.floor_z(y)
        zf = z0 + self.wall_height
        rise = max(0.15, self.crown_at(y) - self.wall_height)
        pts_in: list[tuple[float, float]] = []
        for k in range(N_ARCH + 1):
            t = k / N_ARCH
            if self.vault_shape == "circular":
                ang = math.pi * (1.0 - t)
                x = hw * math.cos(ang)
                z = zf + rise * math.sin(ang)
            elif self.vault_shape == "pointed":
                u = (t - 0.5) * 2.0
                x = hw * u
                z = zf + rise * math.sqrt(max(0.0, 1.0 - (abs(u) * 0.85) ** 2)) / math.sqrt(1.0)
                if k in (0, N_ARCH):
                    z = zf
                else:
                    # Smooth pointed Gothic arc rising from (±hw, zf) to (0, zf + rise)
                    s_frac = (0.5 - abs(t - 0.5)) * 2.0
                    z = zf + rise * (1.0 - (1.0 - s_frac) ** 1.45)
            else:
                # Teardrop oval springing steeper near sides, rounded crown
                s_frac = (0.5 - abs(t - 0.5)) * 2.0
                ang = math.pi * (1.0 - t)
                x = hw * math.cos(ang)
                z = zf + rise * (math.sin(ang) ** 0.82 if k not in (0, N_ARCH) else 0.0)
            pts_in.append((x, z))

        # Outward normals perpendicular to arch chord (horizontal endpoints for flush joints)
        pts_out: list[tuple[float, float]] = []
        for k in range(N_ARCH + 1):
            xi, zi = pts_in[k]
            if k == 0:
                pts_out.append((xi - self.wall, zi))
            elif k == N_ARCH:
                pts_out.append((xi + self.wall, zi))
            else:
                x_prev, z_prev = pts_in[k - 1]
                x_next, z_next = pts_in[k + 1]
                tx, tz = x_next - x_prev, z_next - z_prev
                nx, nz = -tz, tx
                mag = max(1e-9, math.hypot(nx, nz))
                pts_out.append((xi + self.wall * nx / mag, zi + self.wall * nz / mag))
        return pts_in, pts_out

    @property
    def total_slope_rise(self) -> float:
        return self.length * math.tan(math.radians(self.slope_deg)) + self.step_rise

    @property
    def top_y(self) -> float:
        return self.length + self.throat_length + self.chimney_depth + self.chimney_wall

    @property
    def front_y(self) -> float:
        return -self.fb_length - self.fb_wall if self.fb_mode == "dogi-front" else -self.wall

    @property
    def min_z(self) -> float:
        pit_drop = (
            self.below_grate + self.floor_thickness
            if self.below_grate > 0
            else self.floor_thickness
        )
        if self.fb_mode == "dogi-front":
            return min(
                -self.floor_thickness,
                -self.fb_length * math.tan(math.radians(self.slope_deg)) - self.floor_thickness,
            )
        return -pit_drop

    @property
    def top_z(self) -> float:
        z_tunnel = self.total_slope_rise + self.crown_back + self.wall
        z_stack = self.total_slope_rise + self.chimney_height + self.damper_thickness
        return max(z_tunnel, z_stack)

    @property
    def chamber_volume(self) -> float:
        steps = 20
        vol = 0.0
        dy = self.length / steps
        for i in range(steps):
            y = (i + 0.5) * dy
            w = self.width_at(y)
            cr = self.crown_at(y)
            area = w * self.wall_height + math.pi * 0.25 * w * max(0.1, cr - self.wall_height)
            vol += area * dy
        return vol

    @property
    def exit_area(self) -> float:
        if self.chimney_mode == "twin":
            return (self.chimney_width + self.chimney_width_right) * self.chimney_depth
        return self.chimney_width * self.chimney_depth

    @property
    def grate_area(self) -> float:
        return self.fb_width * self.fb_length

    @property
    def air_area(self) -> float:
        a = self.air_count * self.air_width * self.air_height if self.air_count > 0 else 0.0
        if self.fb_mode == "mouth-front":
            a += max(0.08, self.stoke_width * self.stoke_height * 0.5)
        return max(0.08, a)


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


type TubeKilnSolid = Solid[TubeKilnGeometry]


def _side_cutters(g: TubeKilnGeometry) -> list[bd.Part]:
    """Cutters for side doors and side stoke ports along flanks."""
    cutters: list[bd.Part] = []
    if g.side_door_count > 0:
        for di in range(g.side_door_count):
            yc = g.length * (di + 0.5) / g.side_door_count
            zf = g.floor_z(yc)
            hw = g.width_at(yc) / 2.0
            sides = ("right", "left") if g.side_door_side == "both" else (g.side_door_side,)
            for sd in sides:
                x0, x1 = (
                    (hw - 0.15, hw + g.wall + 0.25)
                    if sd == "right"
                    else (-hw - g.wall - 0.25, -hw + 0.15)
                )
                cutters.append(
                    box(
                        (x0, yc - g.side_door_width / 2.0, zf),
                        (x1, yc + g.side_door_width / 2.0, zf + g.side_door_height),
                    )
                )
    if g.side_stoke_count > 0:
        per_row = max(1, g.side_stoke_count // max(1, g.side_stoke_rows))
        for r_idx in range(g.side_stoke_rows):
            for si in range(per_row):
                yc = g.length * (0.14 + 0.72 * (si + 0.5) / per_row)
                zf = g.floor_z(yc)
                cr = g.crown_at(yc)
                z_mid = zf + cr * (0.34 if (g.side_stoke_rows > 1 and r_idx == 0) else 0.62)
                hw = g.width_at(yc) / 2.0
                for sx0, sx1 in (
                    (-hw - g.wall - 0.25, -0.15 * hw),
                    (0.15 * hw, hw + g.wall + 0.25),
                ):
                    cutters.append(
                        box(
                            (sx0, yc - g.side_stoke_width / 2.0, z_mid - g.side_stoke_height / 2.0),
                            (sx1, yc + g.side_stoke_width / 2.0, z_mid + g.side_stoke_height / 2.0),
                        )
                    )
    return cutters


def _arch_x_at_z(pts: Sequence[tuple[float, float]], z_target: float) -> float:
    """Interpolate positive half-width |x| along an arch point polyline at height z_target."""
    # pts goes left-spring -> crown -> right-spring; scan right half (mid..end) for |x| >= 0
    mid = len(pts) // 2
    best_x = abs(pts[-1][0])
    for i in range(mid, len(pts) - 1):
        x0, z0 = abs(pts[i][0]), pts[i][1]
        x1, z1 = abs(pts[i + 1][0]), pts[i + 1][1]
        if (z0 <= z_target <= z1) or (z1 <= z_target <= z0):
            if abs(z1 - z0) < 1e-9:
                return max(x0, x1)
            t = (z_target - z0) / (z1 - z0)
            return x0 + t * (x1 - x0)
    return best_x * 0.65


def _door_plug_parts(
    kiln: TubeKiln,
    g: TubeKilnGeometry,
    floor_solids: Sequence[bd.Part] = (),
    shell_solids: Sequence[bd.Part] = (),
) -> list[KilnPart]:
    """Bricked side doors and clay stoke plugs matching cut apertures cleanly."""
    parts: list[KilnPart] = []
    trim_solids = [*floor_solids, *shell_solids]
    d_mat = kiln.openings.door_material.text()
    p_mat = kiln.openings.plug_material.text()
    if g.side_door_count > 0:
        for di in range(g.side_door_count):
            yc = g.length * (di + 0.5) / g.side_door_count
            zf = min(
                g.floor_z(yc - g.side_door_width / 2.0),
                g.floor_z(yc + g.side_door_width / 2.0),
            )
            hw = g.width_at(yc) / 2.0
            door_h = min(g.side_door_height, g.crown_at(yc) * 0.78)
            sides = ("right", "left") if g.side_door_side == "both" else (g.side_door_side,)
            for sd in sides:
                x0, x1 = (hw + 0.01, hw + g.wall) if sd == "right" else (-hw - g.wall, -hw - 0.01)
                for p in laid.coursed_wall_parts(
                    f"side door {sd} {di + 1}",
                    "door",
                    d_mat,
                    (x0, yc - g.side_door_width / 2.0 + 0.004, zf),
                    (x1, yc + g.side_door_width / 2.0 - 0.004, zf + door_h),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                ):
                    for si, sub in enumerate(_subtract_boxes(p.solid, trim_solids), start=1):
                        parts.append(
                            KilnPart(
                                f"{p.name}.{si}" if si > 1 else p.name, p.kind, p.material, sub
                            )
                        )
    if g.side_stoke_count > 0:
        per_row = max(1, g.side_stoke_count // max(1, g.side_stoke_rows))
        for r_idx in range(g.side_stoke_rows):
            for si in range(per_row):
                yc = g.length * (0.14 + 0.72 * (si + 0.5) / per_row)
                zf = g.floor_z(yc)
                cr = g.crown_at(yc)
                z_mid = zf + cr * (0.34 if (g.side_stoke_rows > 1 and r_idx == 0) else 0.62)
                z_bot = z_mid - g.side_stoke_height / 2.0
                in_p, out_p = g.station_pts(yc)
                xin = _arch_x_at_z(in_p, z_mid)
                xout = _arch_x_at_z(out_p, z_mid)
                for tag, px0, px1 in (
                    ("L", -xout + 0.015, -xin - 0.01),
                    ("R", xin + 0.01, xout - 0.015),
                ):
                    if px1 - px0 < 0.04:
                        px0, px1 = (
                            (-xout + 0.01, -xout + 0.08)
                            if tag == "L"
                            else (xout - 0.08, xout - 0.01)
                        )
                    parts.append(
                        KilnPart(
                            f"stoke plug {tag}{r_idx + 1}.{si + 1}",
                            "peep-brick",
                            p_mat,
                            box(
                                (px0, yc - g.side_stoke_width * 0.45, z_bot),
                                (
                                    px1,
                                    yc + g.side_stoke_width * 0.45,
                                    z_mid + g.side_stoke_height * 0.42,
                                ),
                            ),
                        )
                    )
    return parts


def _shell_parts(
    kiln: TubeKiln, g: TubeKilnGeometry, side_cuts: Sequence[bd.Part]
) -> list[KilnPart]:
    """Lofted tube bays: floor slabs, side walls (when wall_height > 0), voussoirs & banks."""
    parts: list[KilnPart] = []
    w_mat = kiln.chamber.material.text()
    fl_mat = kiln.chamber.floor_material.text()
    bk_mat = kiln.chamber.bank_material.text() if kiln.chamber.bank_material is not None else w_mat
    pit_hw = min(g.width_front / 2.0, g.fb_width / 2.0)
    pit_cut = (
        [
            box(
                (-pit_hw, -0.02, -g.floor_thickness - 0.05),
                (pit_hw, max(0.05, g.fb_length - g.fb_wall), 0.05),
            )
        ]
        if g.fb_mode == "pit-inside"
        else []
    )

    for bi in range(g.bays):
        ya = g.length * bi / g.bays
        yb = g.length * (bi + 1) / g.bays
        hwa, hwb = g.width_at(ya) / 2.0, g.width_at(yb) / 2.0
        za, zb = g.floor_z(ya), g.floor_z(yb)

        p0 = [
            (-hwa - g.wall, ya, za - g.floor_thickness),
            (hwa + g.wall, ya, za - g.floor_thickness),
            (hwa + g.wall, ya, za),
            (-hwa - g.wall, ya, za),
        ]
        p1 = [
            (-hwb - g.wall, yb, zb - g.floor_thickness),
            (hwb + g.wall, yb, zb - g.floor_thickness),
            (hwb + g.wall, yb, zb),
            (-hwb - g.wall, yb, zb),
        ]
        for si, sub in enumerate(_subtract_boxes(_loft_quad(p0, p1), pit_cut), start=1):
            parts.append(KilnPart(f"floor slab b{bi + 1}.{si}", "floor", fl_mat, sub))

        if g.wall_height > 0.01:
            for side in ("left", "right"):
                if side == "left":
                    w0 = [
                        (-hwa - g.wall, ya, za),
                        (-hwa, ya, za),
                        (-hwa, ya, za + g.wall_height),
                        (-hwa - g.wall, ya, za + g.wall_height),
                    ]
                    w1 = [
                        (-hwb - g.wall, yb, zb),
                        (-hwb, yb, zb),
                        (-hwb, yb, zb + g.wall_height),
                        (-hwb - g.wall, yb, zb + g.wall_height),
                    ]
                else:
                    w0 = [
                        (hwa, ya, za),
                        (hwa + g.wall, ya, za),
                        (hwa + g.wall, ya, za + g.wall_height),
                        (hwa, ya, za + g.wall_height),
                    ]
                    w1 = [
                        (hwb, yb, zb),
                        (hwb + g.wall, yb, zb),
                        (hwb + g.wall, yb, zb + g.wall_height),
                        (hwb, yb, zb + g.wall_height),
                    ]
                for si, sub in enumerate(_subtract_boxes(_loft_quad(w0, w1), side_cuts), start=1):
                    parts.append(KilnPart(f"wall {side} b{bi + 1}.{si}", "wall", w_mat, sub))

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
            for si, sub in enumerate(_subtract_boxes(_loft_quad(q0, q1), side_cuts), start=1):
                parts.append(KilnPart(f"vault b{bi + 1} v{k + 1}.{si}", "arch", w_mat, sub))

        if g.has_bank and not side_cuts:
            bw = 0.28
            for side, xi_a, zo_a, xi_b, zo_b in (
                ("left", out_a[0][0], out_a[1][1], out_b[0][0], out_b[1][1]),
                ("right", out_a[-1][0], out_a[-2][1], out_b[-1][0], out_b[-2][1]),
            ):
                sgn = -1.0 if side == "left" else 1.0
                b0 = [
                    (xi_a, ya, za),
                    (xi_a + sgn * bw, ya, za),
                    (xi_a + sgn * bw * 0.45, ya, zo_a),
                    (xi_a, ya, zo_a),
                ]
                b1 = [
                    (xi_b, yb, zb),
                    (xi_b + sgn * bw, yb, zb),
                    (xi_b + sgn * bw * 0.45, yb, zo_b),
                    (xi_b, yb, zb),
                ]
                if side == "left":
                    b0 = [b0[1], b0[0], b0[3], b0[2]]
                    b1 = [b1[1], b1[0], b1[3], b1[2]]
                parts.append(
                    KilnPart(f"hill bank {side} b{bi + 1}", "bank", bk_mat, _loft_quad(b0, b1))
                )
    return parts


def _front_and_firebox_parts(
    kiln: TubeKiln,
    g: TubeKilnGeometry,
    floor_solids: Sequence[bd.Part] = (),
    shell_solids: Sequence[bd.Part] = (),
) -> list[KilnPart]:
    """Front gable closure, dogi extension or pit + grates, bagwall & hollyweird 2nd firebox."""
    parts: list[KilnPart] = []
    fb_mat = kiln.firebox.material.text()
    d_mat = kiln.openings.door_material.text()
    gr_mat = kiln.firebox.grate_material.text() if kiln.firebox.grate_material else fb_mat

    _, out_0 = g.station_pts(0.0)
    hw0 = g.width_front / 2.0
    gable_poly = [
        (-hw0 - g.wall, -g.floor_thickness),
        (hw0 + g.wall, -g.floor_thickness),
        *reversed(out_0),
    ]
    front_slab = profile(gable_poly, -g.wall, 0.0)

    if g.fb_mode == "dogi-front":
        # Open-flue wall-dogi at y = -g.wall..0, plus sloped dogi firebox tunnel from -fb_length..0
        flue_w2 = g.inlet_width / 2.0
        span = g.fb_width * 0.85
        cuts = [
            box(
                (
                    -span / 2.0 + span * (fi + 0.5) / g.inlet_count - flue_w2,
                    -g.wall - 0.05,
                    0.0,
                ),
                (
                    -span / 2.0 + span * (fi + 0.5) / g.inlet_count + flue_w2,
                    0.05,
                    g.inlet_height,
                ),
            )
            for fi in range(g.inlet_count)
        ]
        for si, sub in enumerate(_subtract_boxes(front_slab, cuts), start=1):
            parts.append(KilnPart(f"wall dogi {si}", "front", fb_mat, sub))
        # External sloped dogi tunnel at y = -fb_length .. -wall
        y_d0 = -g.fb_length - g.fb_wall
        y_d1 = -g.wall
        z_d0 = -g.fb_length * math.tan(math.radians(g.slope_deg))
        d_hw = g.fb_width / 2.0
        dh0 = max(0.45, g.crown_front * 0.72)
        dh1 = g.crown_front
        parts.append(
            KilnPart(
                "dogi floor",
                "floor",
                fb_mat,
                _loft_quad(
                    [
                        (-d_hw - g.fb_wall, y_d0, z_d0 - g.floor_thickness),
                        (d_hw + g.fb_wall, y_d0, z_d0 - g.floor_thickness),
                        (d_hw + g.fb_wall, y_d0, z_d0),
                        (-d_hw - g.fb_wall, y_d0, z_d0),
                    ],
                    [
                        (-d_hw - g.fb_wall, y_d1, -g.floor_thickness),
                        (d_hw + g.fb_wall, y_d1, -g.floor_thickness),
                        (d_hw + g.fb_wall, y_d1, 0.0),
                        (-d_hw - g.fb_wall, y_d1, 0.0),
                    ],
                ),
            )
        )
        for tag, x0, x1 in (("left", -d_hw - g.fb_wall, -d_hw), ("right", d_hw, d_hw + g.fb_wall)):
            parts.append(
                KilnPart(
                    f"dogi {tag} wall",
                    "firebox",
                    fb_mat,
                    _loft_quad(
                        [
                            (x0, y_d0, z_d0),
                            (x1, y_d0, z_d0),
                            (x1, y_d0, z_d0 + dh0),
                            (x0, y_d0, z_d0 + dh0),
                        ],
                        [(x0, y_d1, 0.0), (x1, y_d1, 0.0), (x1, y_d1, dh1), (x0, y_d1, dh1)],
                    ),
                )
            )
        parts.append(
            KilnPart(
                "dogi roof",
                "firebox",
                fb_mat,
                _loft_quad(
                    [
                        (-d_hw - g.fb_wall, y_d0, z_d0 + dh0),
                        (d_hw + g.fb_wall, y_d0, z_d0 + dh0),
                        (d_hw + g.fb_wall, y_d0, z_d0 + dh0 + g.fb_wall),
                        (-d_hw - g.fb_wall, y_d0, z_d0 + dh0 + g.fb_wall),
                    ],
                    [
                        (-d_hw - g.fb_wall, y_d1, dh1),
                        (d_hw + g.fb_wall, y_d1, dh1),
                        (d_hw + g.fb_wall, y_d1, dh1 + g.fb_wall),
                        (-d_hw - g.fb_wall, y_d1, dh1 + g.fb_wall),
                    ],
                ),
            )
        )
        # Front collar wall closing dogi mouth cleanly
        mw = min(g.stoke_width or 0.40, d_hw * 1.4)
        mh = min(g.stoke_height or 0.35, dh0 * 0.72)
        dogi_front_cuts = [
            box((-mw / 2.0, y_d0 - g.fb_wall - 0.05, z_d0), (mw / 2.0, y_d0 + 0.05, z_d0 + mh))
        ]
        d_front = box(
            (-d_hw - g.fb_wall, y_d0 - g.fb_wall, z_d0 - g.floor_thickness),
            (d_hw + g.fb_wall, y_d0, z_d0 + dh0 + g.fb_wall),
        )
        for si, sub in enumerate(_subtract_boxes(d_front, dogi_front_cuts), start=1):
            parts.append(KilnPart(f"dogi front face {si}", "front", d_mat, sub))
        return parts

    if g.fb_mode == "mouth-front":
        mw = max(0.30, g.stoke_width)
        mh = min(g.crown_front * 0.75, max(0.30, g.stoke_height))
        mouth_cut = cylinder_at(
            (0.0, -g.wall - 0.05, mh * 0.48), (0.0, 1.0, 0.0), mw / 2.0, g.wall + 0.10
        )
        mouth_box = box((-mw / 2.0, -g.wall - 0.05, 0.0), (mw / 2.0, 0.05, mh * 0.55))
        for si, sub in enumerate(_subtract_boxes(front_slab, (mouth_cut, mouth_box)), start=1):
            parts.append(KilnPart(f"front gable {si}", "front", fb_mat, sub))
        # Bricked lower mouth plug keeping upper stoke gap open cleanly
        parts.append(
            KilnPart(
                "mouth threshold bricking",
                "door",
                d_mat,
                box((-mw / 2.0 + 0.01, -g.wall, 0.0), (mw / 2.0 - 0.01, -0.02, mh * 0.25)),
            )
        )
        return parts

    # pit-inside (ellington, la-borne, conrad, hollyweird)
    pit_z0 = -g.below_grate - g.floor_thickness
    # Extend front gable down to cover sunken ash pit, with air + stoke apertures
    full_poly = [(-hw0 - g.wall, pit_z0), (hw0 + g.wall, pit_z0), *reversed(out_0)]
    front_full = profile(full_poly, -g.wall, 0.0)
    front_cuts: list[bd.Part] = []
    if g.air_count > 0 and g.air_width > 0:
        span_a = min(g.fb_width, hw0 * 1.7)
        for ai in range(g.air_count):
            xc = 0.0 if g.air_count == 1 else span_a * (-0.36 + 0.72 * ai / (g.air_count - 1))
            front_cuts.append(
                box(
                    (xc - g.air_width / 2.0, -g.wall - 0.05, -g.air_height),
                    (xc + g.air_width / 2.0, 0.05, 0.0),
                )
            )
    if g.stoke_count > 0 and g.stoke_width > 0:
        span_s = min(g.fb_width, hw0 * 1.7)
        for si in range(g.stoke_count):
            xc = 0.0 if g.stoke_count == 1 else span_s * (-0.36 + 0.72 * si / (g.stoke_count - 1))
            front_cuts.append(
                box(
                    (xc - g.stoke_width / 2.0, -g.wall - 0.05, g.stoke_z),
                    (xc + g.stoke_width / 2.0, 0.05, g.stoke_z + g.stoke_height),
                )
            )
    for si, sub in enumerate(_subtract_boxes(front_full, front_cuts), start=1):
        parts.append(KilnPart(f"front gable {si}", "front", fb_mat, sub))

    # Bricked stoke shutters over front stoke openings
    if g.stoke_count > 0 and g.stoke_width > 0:
        span_s = min(g.fb_width, hw0 * 1.7)
        for si in range(g.stoke_count):
            xc = 0.0 if g.stoke_count == 1 else span_s * (-0.36 + 0.72 * si / (g.stoke_count - 1))
            parts.append(
                KilnPart(
                    f"front stoke door {si + 1}",
                    "door",
                    d_mat,
                    box(
                        (xc - g.stoke_width * 0.45, -g.wall + 0.01, g.stoke_z),
                        (xc + g.stoke_width * 0.45, -0.01, g.stoke_z + g.stoke_height * 0.85),
                    ),
                )
            )

    # Sunken firebox pit floor & walls strictly below chamber floor slab (z <= -floor_thickness)
    pit_hw = min(hw0, g.fb_width / 2.0)
    parts.append(
        KilnPart(
            "firebox pit floor",
            "floor",
            fb_mat,
            box(
                (-pit_hw - g.fb_wall, 0.0, pit_z0),
                (pit_hw + g.fb_wall, g.fb_length, -g.below_grate),
            ),
        )
    )
    if g.below_grate > g.floor_thickness + 0.01:
        parts.append(
            KilnPart(
                "firebox pit back curb",
                "firebox",
                fb_mat,
                box(
                    (-pit_hw, max(0.02, g.fb_length - g.fb_wall), -g.below_grate),
                    (pit_hw, g.fb_length, -g.floor_thickness),
                ),
            )
        )
        for tag, sx0, sx1 in (
            ("left", -pit_hw - g.fb_wall, -pit_hw),
            ("right", pit_hw, pit_hw + g.fb_wall),
        ):
            parts.append(
                KilnPart(
                    f"firebox pit {tag} cheek",
                    "firebox",
                    fb_mat,
                    box((sx0, 0.0, -g.below_grate), (sx1, g.fb_length, -g.floor_thickness)),
                )
            )
    # Grate bars spanning across pit width (-pit_hw..pit_hw) cleanly above pit floor
    bar_z0 = -g.grate_bar_thickness
    n_bars = max(2, round((g.fb_length - g.fb_wall) / max(0.06, g.grate_pitch)))
    for bi in range(n_bars):
        yc = (bi + 0.5) * (g.fb_length - g.fb_wall) / n_bars
        parts.append(
            KilnPart(
                f"grate bar {bi + 1}",
                "grate",
                gr_mat,
                box(
                    (-pit_hw, yc - g.grate_bar_width / 2.0, bar_z0),
                    (pit_hw, yc + g.grate_bar_width / 2.0, 0.0),
                ),
            )
        )

    # Optional checkerboard bagwall at y = fb_length (e.g. la-borne)
    if g.bagwall_height > 0.01 and g.bagwall_thickness > 0.01:
        bw_hw = g.width_at(g.fb_length) / 2.0
        n_flues = 6
        flue_w = bw_hw * 1.4 / n_flues * 0.45
        bag_cuts = [
            box(
                (
                    -bw_hw * 0.78 + bw_hw * 1.56 * (fi + 0.5) / n_flues - flue_w / 2.0,
                    g.fb_length - 0.05,
                    0.0,
                ),
                (
                    -bw_hw * 0.78 + bw_hw * 1.56 * (fi + 0.5) / n_flues + flue_w / 2.0,
                    g.fb_length + g.bagwall_thickness + 0.05,
                    g.bagwall_height * 0.75,
                ),
            )
            for fi in range(n_flues)
        ]
        for wp in laid.coursed_wall_parts(
            "bagwall",
            "bag-wall",
            fb_mat,
            (-bw_hw, g.fb_length, 0.0),
            (bw_hw, g.fb_length + g.bagwall_thickness, g.bagwall_height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=bag_cuts,
        ):
            for si, sub in enumerate(_subtract_boxes(wp.solid, floor_solids), start=1):
                parts.append(
                    KilnPart(f"{wp.name}.{si}" if si > 1 else wp.name, wp.kind, wp.material, sub)
                )

    # Optional Hollyweird 2nd transverse firebox behind chamber wall-1-2
    if g.fb2_width > 0.01 and g.baffle_first_frac is not None:
        y_wall = g.length * g.baffle_first_frac + g.baffle_thickness
        zf2 = g.floor_z(y_wall)
        hw2 = g.width_at(y_wall) / 2.0
        n2 = max(3, round(g.fb2_width / 0.12))
        for bi in range(n2):
            xc_g = y_wall + (bi + 0.5) * g.fb2_width / n2
            z_bar = g.floor_z(xc_g + 0.025)
            hw_bar = g.width_at(xc_g) / 2.0
            parts.append(
                KilnPart(
                    f"fb2 grate bar {bi + 1}",
                    "grate",
                    gr_mat,
                    box(
                        (-hw_bar, xc_g - 0.025, z_bar),
                        (hw_bar, xc_g + 0.025, z_bar + g.grate_bar_thickness),
                    ),
                )
            )
        if g.fb2_door_width > 0:
            plug = box(
                (-hw2 - g.wall * 0.85, y_wall + 0.05, zf2),
                (-hw2, y_wall + g.fb2_width * 0.85, zf2 + g.fb2_stoke_height),
            )
            for si, sub in enumerate(
                _subtract_boxes(plug, [*floor_solids, *shell_solids]), start=1
            ):
                parts.append(
                    KilnPart(
                        f"fb2 side stoke plug.{si}" if si > 1 else "fb2 side stoke plug",
                        "peep-brick",
                        kiln.openings.plug_material.text(),
                        sub,
                    )
                )
    return parts


def _baffle_and_rear_parts(
    kiln: TubeKiln,
    g: TubeKilnGeometry,
    floor_solids: Sequence[bd.Part] = (),
    shell_solids: Sequence[bd.Part] = (),
    plug_solids: Sequence[bd.Part] = (),
) -> list[KilnPart]:
    """Optional internal arched baffles, rear closure/throat, chimneys & shelf stacks."""
    parts: list[KilnPart] = []
    w_mat = kiln.chamber.material.text()
    c_mat = kiln.chimney.material.text()
    dm_mat = kiln.chimney.damper_material.text()

    if g.baffle_count > 0:
        b_mat = kiln.baffles.material.text() if kiln.baffles is not None else w_mat
        for bi in range(g.baffle_count):
            frac = (
                g.baffle_first_frac
                if (g.baffle_first_frac is not None and g.baffle_count == 1)
                else (bi + 1) / (g.baffle_count + 1)
            )
            yc = g.length * frac
            zf = g.floor_z(yc)
            hw = g.width_at(yc) / 2.0
            b_cuts = [
                box(
                    (
                        -hw * 0.78
                        + hw * 1.56 * (fi + 0.5) / g.baffle_flue_count
                        - g.baffle_flue_width / 2.0,
                        yc - 0.05,
                        zf,
                    ),
                    (
                        -hw * 0.78
                        + hw * 1.56 * (fi + 0.5) / g.baffle_flue_count
                        + g.baffle_flue_width / 2.0,
                        yc + g.baffle_thickness + 0.05,
                        zf + g.baffle_flue_height,
                    ),
                )
                for fi in range(g.baffle_flue_count)
            ]
            # Loft internal baffle wall along sloped/tapered inner tunnel contour
            in_a, _ = g.station_pts(yc)
            in_b, _ = g.station_pts(yc + g.baffle_thickness)
            zf_b = g.floor_z(yc + g.baffle_thickness)
            hw_b = g.width_at(yc + g.baffle_thickness) / 2.0
            poly_a = (
                [(-hw, yc, zf), (hw, yc, zf), *[(p[0], yc, p[1]) for p in reversed(in_a)]]
                if g.wall_height > 0.01
                else [(p[0], yc, p[1]) for p in reversed(in_a)]
            )
            poly_b = (
                [
                    (-hw_b, yc + g.baffle_thickness, zf_b),
                    (hw_b, yc + g.baffle_thickness, zf_b),
                    *[(p[0], yc + g.baffle_thickness, p[1]) for p in reversed(in_b)],
                ]
                if g.wall_height > 0.01
                else [(p[0], yc + g.baffle_thickness, p[1]) for p in reversed(in_b)]
            )
            inner_slab = _loft_quad(poly_a, poly_b)
            for sub_v in _subtract_boxes(inner_slab, [*floor_solids, *shell_solids, *plug_solids]):
                for si, sub in enumerate(_subtract_boxes(sub_v, b_cuts), start=1):
                    parts.append(KilnPart(f"baffle {bi + 1}.{si}", "wall-brick", b_mat, sub))

    # Rear end wall at y = length + throat cut
    y_end = g.length
    zf_end = g.floor_z(y_end)
    hw_end = g.width_back / 2.0
    _, out_e = g.station_pts(y_end)
    end_poly = [
        (-hw_end - g.wall, zf_end - g.floor_thickness),
        (hw_end + g.wall, zf_end - g.floor_thickness),
        *reversed(out_e),
    ]
    end_slab = profile(end_poly, y_end, y_end + g.wall)

    if g.chimney_mode == "end-holes":
        span_h = hw_end * 1.3
        h_r = 0.09
        cuts = [
            cylinder_at(
                (
                    -span_h / 2.0 + span_h * (hi + 0.5) / g.end_hole_count,
                    y_end - 0.05,
                    zf_end + g.crown_back * 0.42,
                ),
                (0.0, 1.0, 0.0),
                h_r,
                g.wall + 0.15,
            )
            for hi in range(g.end_hole_count)
        ]
        for si, sub in enumerate(_subtract_boxes(end_slab, cuts), start=1):
            parts.append(KilnPart(f"end flue wall {si}", "front", w_mat, sub))
    elif g.chimney_mode == "hill-flue":
        r_pipe = g.chimney_width / 2.0
        hole = box(
            (-r_pipe, y_end - 0.05, zf_end), (r_pipe, y_end + g.wall + 0.05, zf_end + r_pipe * 1.4)
        )
        for si, sub in enumerate(_subtract_boxes(end_slab, (hole,)), start=1):
            parts.append(KilnPart(f"rear hill wall {si}", "front", w_mat, sub))
        outer_r = r_pipe + g.chimney_wall
        y_c0 = y_end + g.wall
        yc_riser = y_c0 + outer_r
        y_c1 = max(y_c0 + g.chimney_depth, yc_riser + r_pipe)
        z_collar_top = zf_end + r_pipe * 1.4 + g.chimney_wall
        flue_box = box(
            (-outer_r, y_c0, zf_end - g.floor_thickness),
            (outer_r, y_c1 + g.chimney_wall, z_collar_top),
        )
        flue_h_cut = box((-r_pipe, y_c0 - 0.05, zf_end), (r_pipe, yc_riser, zf_end + r_pipe * 1.4))
        flue_v_cut = cylinder_at(
            (0.0, yc_riser, zf_end), (0.0, 0.0, 1.0), r_pipe, z_collar_top - zf_end + 0.05
        )
        for si, sub in enumerate(_subtract_boxes(flue_box, (flue_h_cut, flue_v_cut)), start=1):
            parts.append(KilnPart(f"hill flue collar {si}", "chimney-base", c_mat, sub))
        # Cylindrical riser chimney collar atop hill-flue collar roof
        riser = cylinder_at(
            (0.0, yc_riser, z_collar_top), (0.0, 0.0, 1.0), outer_r, g.chimney_height
        ) - cylinder_at(
            (0.0, yc_riser, z_collar_top - 0.05), (0.0, 0.0, 1.0), r_pipe, g.chimney_height + 0.1
        )
        assert isinstance(riser, bd.Part)
        parts.append(KilnPart("hill chimney shaft", "chimney", c_mat, riser))
    elif g.chimney_mode == "twin":
        # Rear wall cut by twin left/right flue exits + optional door bricking in center
        tw_l = g.chimney_width
        tw_r = g.chimney_width_right
        xc_l = -hw_end * 0.52
        xc_r = hw_end * 0.52
        fl_h = min(g.crown_back * 0.65, 0.55)
        cuts = [
            box(
                (xc_l - tw_l / 2.0, y_end - 0.05, zf_end),
                (xc_l + tw_l / 2.0, y_end + g.wall + 0.05, zf_end + fl_h),
            ),
            box(
                (xc_r - tw_r / 2.0, y_end - 0.05, zf_end),
                (xc_r + tw_r / 2.0, y_end + g.wall + 0.05, zf_end + fl_h),
            ),
        ]
        for si, sub in enumerate(_subtract_boxes(end_slab, cuts), start=1):
            parts.append(KilnPart(f"rear end wall {si}", "front", w_mat, sub))
        y_c0 = y_end + g.wall
        y_c1 = y_c0 + g.chimney_depth
        for tag, xc, w_ch in (("left", xc_l, tw_l), ("right", xc_r, tw_r)):
            parts.append(
                KilnPart(
                    f"twin stack {tag} base",
                    "chimney-base",
                    c_mat,
                    box(
                        (xc - w_ch / 2.0 - g.chimney_wall, y_c0, zf_end - g.floor_thickness),
                        (xc + w_ch / 2.0 + g.chimney_wall, y_c1 + g.chimney_wall, zf_end),
                    ),
                )
            )
            stack_parts = laid.coursed_wall_parts(
                f"twin stack {tag} rear",
                "chimney",
                c_mat,
                (xc - w_ch / 2.0 - g.chimney_wall, y_c1, zf_end),
                (
                    xc + w_ch / 2.0 + g.chimney_wall,
                    y_c1 + g.chimney_wall,
                    zf_end + g.chimney_height,
                ),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
            parts.extend(stack_parts)
            # Solid rectangular flue walls connecting end wall to rear stack
            for st_tag, sx0, sx1 in (
                ("L", xc - w_ch / 2.0 - g.chimney_wall, xc - w_ch / 2.0),
                ("R", xc + w_ch / 2.0, xc + w_ch / 2.0 + g.chimney_wall),
            ):
                parts.append(
                    KilnPart(
                        f"twin stack {tag} cheek {st_tag}",
                        "chimney",
                        c_mat,
                        box((sx0, y_c0, zf_end), (sx1, y_c1, zf_end + g.chimney_height)),
                    )
                )
            parts.append(
                KilnPart(
                    f"twin stack {tag} front",
                    "chimney",
                    c_mat,
                    box(
                        (xc - w_ch / 2.0, y_c0, zf_end + fl_h),
                        (xc + w_ch / 2.0, y_c0 + g.chimney_wall, zf_end + g.chimney_height),
                    ),
                )
            )
            parts.append(
                KilnPart(
                    f"twin damper {tag}",
                    "damper",
                    dm_mat,
                    box(
                        (xc - w_ch / 2.0 - g.chimney_wall, y_c0, zf_end + g.chimney_height),
                        (
                            xc + w_ch / 2.0 + g.chimney_wall,
                            y_c1 + g.chimney_wall,
                            zf_end + g.chimney_height + g.damper_thickness,
                        ),
                    ),
                )
            )
    else:
        # rear-stack via throat duct
        tw2 = g.throat_width / 2.0
        th = min(g.throat_height, g.crown_back)
        t_cut = box((-tw2, y_end - 0.05, zf_end), (tw2, y_end + g.wall + 0.05, zf_end + th))
        for si, sub in enumerate(_subtract_boxes(end_slab, (t_cut,)), start=1):
            parts.append(KilnPart(f"rear end wall {si}", "front", w_mat, sub))
        y_t0 = y_end + g.wall
        y_t1 = y_t0 + g.throat_length
        parts.append(
            KilnPart(
                "throat floor",
                "chimney-base",
                c_mat,
                box(
                    (-tw2 - g.wall, y_t0, zf_end - g.floor_thickness), (tw2 + g.wall, y_t1, zf_end)
                ),
            )
        )
        for tag, sx0, sx1 in (("left", -tw2 - g.wall, -tw2), ("right", tw2, tw2 + g.wall)):
            parts.append(
                KilnPart(
                    f"throat {tag} wall",
                    "chimney-base",
                    c_mat,
                    box((sx0, y_t0, zf_end), (sx1, y_t1, zf_end + th)),
                )
            )
        parts.append(
            KilnPart(
                "throat roof",
                "chimney-base",
                c_mat,
                box((-tw2 - g.wall, y_t0, zf_end + th), (tw2 + g.wall, y_t1, zf_end + th + g.wall)),
            )
        )
        cw2 = g.chimney_width / 2.0
        cw_out = cw2 + g.chimney_wall
        y_c0 = y_t1
        y_c1 = y_c0 + g.chimney_depth
        # Join collar from throat to chimney footprint cleanly without overlaps
        col_hw = max(cw_out, tw2 + g.wall)
        parts.append(
            KilnPart(
                "chimney hearth pad",
                "chimney-base",
                c_mat,
                box(
                    (-col_hw, y_c0, zf_end - g.floor_thickness),
                    (col_hw, y_c1 + g.chimney_wall, zf_end),
                ),
            )
        )
        if col_hw > cw_out + 0.005:
            for tag, ax0, ax1 in (("left", -col_hw, -cw_out), ("right", cw_out, col_hw)):
                parts.append(
                    KilnPart(
                        f"throat shoulder {tag}",
                        "chimney-base",
                        c_mat,
                        box(
                            (ax0, y_c0, zf_end), (ax1, y_c0 + g.chimney_wall, zf_end + th + g.wall)
                        ),
                    )
                )
        z_top = zf_end + g.chimney_height
        parts.extend(
            laid.coursed_wall_parts(
                "chimney back wall",
                "chimney",
                c_mat,
                (-cw_out, y_c1, zf_end),
                (cw_out, y_c1 + g.chimney_wall, z_top),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
        parts.extend(
            laid.coursed_wall_parts(
                "chimney front wall",
                "chimney",
                c_mat,
                (-cw_out, y_c0, zf_end + th),
                (cw_out, y_c0 + g.chimney_wall, z_top),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
        for tag, sx0, sx1 in (("left", -cw_out, -cw2), ("right", cw2, cw_out)):
            parts.extend(
                laid.coursed_wall_parts(
                    f"chimney {tag} wall",
                    "chimney",
                    c_mat,
                    (sx0, y_c0 + g.chimney_wall, zf_end),
                    (sx1, y_c1, z_top),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                )
            )
            parts.append(
                KilnPart(
                    f"chimney lower corner {tag}",
                    "chimney-base",
                    c_mat,
                    box((sx0, y_c0, zf_end), (sx1, y_c0 + g.chimney_wall, zf_end + th)),
                )
            )
        parts.append(
            KilnPart(
                "chimney top damper",
                "damper",
                dm_mat,
                box(
                    (-cw_out, y_c0, z_top),
                    (cw_out, y_c1 + g.chimney_wall, z_top + g.damper_thickness),
                ),
            )
        )

    # Stacked setter shelves inside chamber (clear of vault, baffles, fb2 & sloped floor)
    w_lim = 0.48 if g.wall_height < 0.05 else 0.72
    h_lim = 0.44 if g.wall_height < 0.05 else 0.62
    sd = min(g.shelf_depth, g.length * 0.35)
    if g.baffle_count > 1:
        cham_len = g.length / (g.baffle_count + 1)
        sd = min(sd, max(0.20, cham_len - g.baffle_thickness - 0.16))
        yc_set = (
            g.length * (g.baffle_count // 2 + 0.5) / (g.baffle_count + 1) + 0.5 * g.baffle_thickness
        )
    elif g.fb2_width > 0.01 and g.baffle_first_frac is not None:
        yc_set = max(
            g.length * 0.62,
            g.length * g.baffle_first_frac + g.baffle_thickness + g.fb2_width + sd * 0.65,
        )
        yc_set = min(yc_set, g.length - sd * 0.65)
    else:
        yc_set = max(g.fb_length + g.shelf_depth * 0.65, g.length * 0.52)
        yc_set = min(yc_set, g.length - g.shelf_depth * 0.65)
    zf_s = g.floor_z(yc_set + sd * 0.35)
    sw = min(g.shelf_width, g.width_at(yc_set) * w_lim)
    ps = min(g.post_size, sw * 0.14)
    tier_h = max(0.06, (g.crown_at(yc_set) * h_lim - g.tiers * g.shelf_thickness) / g.tiers)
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
                pieces = _subtract_boxes(post_box, floor_solids)
                if pieces:
                    post_box = pieces[0]
            parts.append(KilnPart(f"setting post t{tier} #{pi}", "post", w_mat, post_box))
        shelf_b: bd.Part = box(
            (-sw / 2.0, yc_set - sd / 2.0, z + tier_h),
            (sw / 2.0, yc_set + sd / 2.0, z + tier_h + g.shelf_thickness),
        )
        if shell_solids:
            trimmed = _subtract_boxes(shelf_b, shell_solids)
            if trimmed:
                shelf_b = trimmed[0]
        parts.append(
            KilnPart(f"setting shelf {tier}", "shelf", kiln.chamber.floor_material.text(), shelf_b)
        )
        z += tier_h + g.shelf_thickness

    return parts


def build(kiln: TubeKiln) -> TubeKilnSolid:
    """Build the OpenCascade brick-by-brick solid of a tube / anagama / groundhog / tunnel kiln."""
    g = TubeKilnGeometry.of(kiln)
    side_cuts = _side_cutters(g)
    shell = _shell_parts(kiln, g, side_cuts)
    floor_solids = [p.solid for p in shell if p.kind == "floor"]
    wall_vault_solids = [p.solid for p in shell if p.kind in ("wall", "arch")]
    door_plugs = _door_plug_parts(kiln, g, floor_solids, wall_vault_solids)
    front_fb = _front_and_firebox_parts(kiln, g, floor_solids, wall_vault_solids)
    plug_solids = [p.solid for p in (*door_plugs, *front_fb) if p.kind in ("door", "peep-brick")]
    parts: list[KilnPart] = [
        *shell,
        *door_plugs,
        *front_fb,
        *_baffle_and_rear_parts(kiln, g, floor_solids, wall_vault_solids, plug_solids),
    ]
    return Solid(g, tuple(parts))
