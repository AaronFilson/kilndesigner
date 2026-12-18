"""Brick-by-brick OpenCascade rectangular downdraft kilns (gas, coal & drip oil)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import build123d as bd
from pydantic import Field

from kilndesigner.resolved import laid
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.plumbing import PlumbingConfig
from kilndesigner.resolved.solid import MM, KilnPart, Solid, box, cylinder_at, profile
from kilndesigner.resolved.steel import Member, Steel, TrackRail, angle


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class DowndraftChamber(Strict):
    width: Value
    length: Value
    height: Value
    wall: Value
    battered_base_wall: Value | None = None
    floor_thickness: Value
    plinth_height: Value | None = None
    plinth_material: Value | None = None
    roof_shape: Value
    roof_rise: Value
    roof_thickness: Value
    back_wall_thickness: Value
    material: Value
    floor_material: Value
    roof_material: Value


class DowndraftBurnerOrFirebox(Strict):
    mode: Value  # "gas-venturi" | "coal-sides" | "oil-drip"
    count: Value
    width: Value
    depth: Value
    height: Value
    wall: Value
    material: Value
    fuel: Value
    heating_value: Value | None = None
    moisture: Value | None = None
    air_ratio: Value
    reducing_ratio: Value | None = None
    reduce_from: Value | None = None
    climb: Value
    # Gas Venturi specific
    input_each: Value | None = None
    channel_width: Value | None = None
    port_width: Value | None = None
    port_height: Value | None = None
    # Coal sides / oil drip specifics
    grate_bar_count: Value | None = None
    grate_bar_size: Value | None = None
    grate_material: Value | None = None
    below_grate: Value | None = None
    bagwall_height: Value | None = None
    bagwall_thickness: Value | None = None
    bagwall_gap: Value | None = None
    drip_plate_count: Value | None = None
    drip_plate_width: Value | None = None
    drip_plate_length: Value | None = None


class DowndraftExits(Strict):
    count: Value
    rows_x: Value
    rows_y: Value
    hole_width: Value
    hole_length: Value
    channel_count: Value
    channel_width: Value
    channel_height: Value
    connection_length: Value
    connection_width: Value
    connection_height: Value
    wall: Value
    material: Value


class DowndraftStack(Strict):
    shape: Value  # "square" | "tapered-round"
    width: Value
    top_width: Value | None = None
    depth: Value
    height: Value
    wall: Value
    damper_thickness: Value
    material: Value
    damper_material: Value


class DowndraftDoor(Strict):
    width: Value
    height: Value
    material: Value


class DowndraftSetting(Strict):
    shelf_width: Value
    shelf_depth: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value


class DowndraftFrame(Strict):
    post_size: Value
    present: Value


class DowndraftShell(Strict):
    emissivity: Value


class DowndraftFuelPrinted(Strict):
    chamber_width: Value | None = None
    chamber_length: Value | None = None
    crown_height: Value | None = None
    chimney_height: Value | None = None
    exit_count: Value | None = None


class DowndraftFuelKiln(Resolved):
    """Rectangular downdraft kiln (gas fiber envelope, coal battered-wall, or gravity-drip oil)."""

    kind: Literal["downdraft-fuel"]
    brick: BrickModule
    chamber: DowndraftChamber
    firing_system: DowndraftBurnerOrFirebox
    exits: DowndraftExits
    chimney: DowndraftStack
    setting: DowndraftSetting
    shell: DowndraftShell
    load: Load
    site: Site
    rating: Rating
    door: DowndraftDoor | None = None
    frame: DowndraftFrame | None = None
    plumbing: PlumbingConfig | None = None
    printed: DowndraftFuelPrinted = Field(default_factory=DowndraftFuelPrinted)


@dataclass(frozen=True)
class DowndraftFuelGeometry:
    brick_length: float
    brick_width: float
    brick_thickness: float
    width: float
    length: float
    height: float
    wall: float
    battered_base_wall: float
    floor_thickness: float
    plinth_height: float
    roof_shape: Literal["flat", "stilted", "circular"]
    roof_rise: float
    roof_thickness: float
    back_wall_thickness: float
    mode: Literal["gas-venturi", "coal-sides", "oil-drip"]
    fb_count: int
    fb_width: float
    fb_depth: float
    fb_height: float
    fb_wall: float
    channel_width: float
    port_width: float
    port_height: float
    grate_bar_count: int
    grate_bar_size: float
    below_grate: float
    bagwall_height: float
    bagwall_thickness: float
    bagwall_gap: float
    drip_plate_count: int
    drip_plate_width: float
    drip_plate_length: float
    exit_count: int
    rows_x: int
    rows_y: int
    hole_width: float
    hole_length: float
    channel_count: int
    flue_channel_width: float
    flue_channel_height: float
    connection_length: float
    connection_width: float
    connection_height: float
    flue_wall: float
    chimney_shape: Literal["square", "tapered-round"]
    chimney_width: float
    chimney_top_width: float
    chimney_depth: float
    chimney_height: float
    chimney_wall: float
    damper_thickness: float
    door_width: float
    door_height: float
    frame_post_size: float
    has_frame: bool
    shelf_width: float
    shelf_depth: float
    shelf_thickness: float
    tiers: int
    post_size: float

    @classmethod
    def of(cls, kiln: DowndraftFuelKiln) -> DowndraftFuelGeometry:
        b, c, fs, ex, ch, st = (
            kiln.brick,
            kiln.chamber,
            kiln.firing_system,
            kiln.exits,
            kiln.chimney,
            kiln.setting,
        )
        rs = c.roof_shape.text()
        if rs not in ("flat", "stilted", "circular"):
            raise ValueError(
                f"chamber.roof_shape must be 'flat', 'stilted', or 'circular'; got {rs!r}"
            )
        roof_shape: Literal["flat", "stilted", "circular"] = (
            "flat" if rs == "flat" else ("stilted" if rs == "stilted" else "circular")
        )
        md = fs.mode.text()
        if md not in ("gas-venturi", "coal-sides", "oil-drip"):
            raise ValueError(
                f"firing_system.mode must be 'gas-venturi', 'coal-sides', or 'oil-drip'; got {md!r}"
            )
        mode: Literal["gas-venturi", "coal-sides", "oil-drip"] = (
            "gas-venturi"
            if md == "gas-venturi"
            else ("coal-sides" if md == "coal-sides" else "oil-drip")
        )
        cs = ch.shape.text()
        if cs not in ("square", "tapered-round"):
            raise ValueError(f"chimney.shape must be 'square' or 'tapered-round'; got {cs!r}")
        chimney_shape: Literal["square", "tapered-round"] = (
            "square" if cs == "square" else "tapered-round"
        )
        fr = kiln.frame
        dr = kiln.door
        g = cls(
            brick_length=b.length.metres(),
            brick_width=b.width.metres(),
            brick_thickness=b.thickness.metres(),
            width=c.width.metres(),
            length=c.length.metres(),
            height=c.height.metres(),
            wall=c.wall.metres(),
            battered_base_wall=(
                c.battered_base_wall.metres()
                if c.battered_base_wall is not None
                else c.wall.metres()
            ),
            floor_thickness=c.floor_thickness.metres(),
            plinth_height=c.plinth_height.metres() if c.plinth_height is not None else 0.0,
            roof_shape=roof_shape,
            roof_rise=c.roof_rise.metres(),
            roof_thickness=c.roof_thickness.metres(),
            back_wall_thickness=c.back_wall_thickness.metres(),
            mode=mode,
            fb_count=fs.count.count(),
            fb_width=fs.width.metres(),
            fb_depth=fs.depth.metres(),
            fb_height=fs.height.metres(),
            fb_wall=fs.wall.metres(),
            channel_width=fs.channel_width.metres() if fs.channel_width is not None else 0.0,
            port_width=fs.port_width.metres() if fs.port_width is not None else 0.15,
            port_height=fs.port_height.metres() if fs.port_height is not None else 0.25,
            grate_bar_count=fs.grate_bar_count.count() if fs.grate_bar_count is not None else 0,
            grate_bar_size=fs.grate_bar_size.metres() if fs.grate_bar_size is not None else 0.04,
            below_grate=fs.below_grate.metres() if fs.below_grate is not None else 0.0,
            bagwall_height=fs.bagwall_height.metres() if fs.bagwall_height is not None else 0.0,
            bagwall_thickness=fs.bagwall_thickness.metres()
            if fs.bagwall_thickness is not None
            else 0.0,
            bagwall_gap=fs.bagwall_gap.metres() if fs.bagwall_gap is not None else 0.20,
            drip_plate_count=fs.drip_plate_count.count() if fs.drip_plate_count is not None else 0,
            drip_plate_width=fs.drip_plate_width.metres()
            if fs.drip_plate_width is not None
            else 0.127,
            drip_plate_length=fs.drip_plate_length.metres()
            if fs.drip_plate_length is not None
            else 0.2286,
            exit_count=ex.count.count(),
            rows_x=ex.rows_x.count(),
            rows_y=ex.rows_y.count(),
            hole_width=ex.hole_width.metres(),
            hole_length=ex.hole_length.metres(),
            channel_count=ex.channel_count.count(),
            flue_channel_width=ex.channel_width.metres(),
            flue_channel_height=ex.channel_height.metres(),
            connection_length=ex.connection_length.metres(),
            connection_width=ex.connection_width.metres(),
            connection_height=ex.connection_height.metres(),
            flue_wall=ex.wall.metres(),
            chimney_shape=chimney_shape,
            chimney_width=ch.width.metres(),
            chimney_top_width=ch.top_width.metres()
            if ch.top_width is not None
            else ch.width.metres(),
            chimney_depth=ch.depth.metres(),
            chimney_height=ch.height.metres(),
            chimney_wall=ch.wall.metres(),
            damper_thickness=ch.damper_thickness.metres(),
            door_width=dr.width.metres() if dr is not None else 0.0,
            door_height=dr.height.metres() if dr is not None else 0.0,
            frame_post_size=fr.post_size.metres() if fr is not None else 0.05,
            has_frame=bool(fr is not None and fr.present.number() > 0),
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
                self.height,
                self.wall,
                self.floor_thickness,
                self.roof_thickness,
            )
            <= 0
        ):
            raise ValueError("chamber and shell dimensions must be positive")
        if self.roof_shape != "flat" and self.roof_rise <= 0:
            raise ValueError("vaulted or stilted roof requires positive roof_rise")
        if (
            self.fb_count < 1
            or min(self.fb_width, self.fb_depth, self.fb_height, self.fb_wall) <= 0
        ):
            raise ValueError("firing system dimensions must be positive")
        if (
            min(
                self.hole_width,
                self.hole_length,
                self.flue_channel_width,
                self.flue_channel_height,
                self.connection_length,
                self.connection_width,
                self.connection_height,
                self.flue_wall,
            )
            <= 0
        ):
            raise ValueError("floor exit and flue dimensions must be positive")
        if self.rows_x * self.rows_y < self.exit_count:
            raise ValueError("exit grid rows_x * rows_y must cover exit count")
        if (
            min(
                self.chimney_width,
                self.chimney_top_width,
                self.chimney_depth,
                self.chimney_height,
                self.chimney_wall,
                self.damper_thickness,
            )
            <= 0
        ):
            raise ValueError("chimney dimensions must be positive")
        if (
            self.tiers < 1
            or min(self.shelf_width, self.shelf_depth, self.shelf_thickness, self.post_size) <= 0
        ):
            raise ValueError("setting furniture must be positive")

    @property
    def pit_floor_z(self) -> float:
        return -self.floor_thickness - self.flue_channel_height

    @property
    def foundation_z(self) -> float:
        return self.pit_floor_z - self.floor_thickness

    @property
    def roof_top_z(self) -> float:
        return (
            self.height
            + (0.0 if self.roof_shape == "flat" else self.roof_rise)
            + self.roof_thickness
        )

    @property
    def top_z(self) -> float:
        return max(self.roof_top_z, self.pit_floor_z + self.chimney_height + self.damper_thickness)

    @property
    def front_y(self) -> float:
        return -self.wall

    @property
    def stack_front_y(self) -> float:
        return self.length + self.back_wall_thickness + self.connection_length

    @property
    def top_y(self) -> float:
        return self.stack_front_y + self.chimney_depth + self.chimney_wall

    @property
    def chamber_volume(self) -> float:
        seg_a = 0.0 if self.roof_shape == "flat" else math.pi * 0.25 * self.width * self.roof_rise
        return (self.width * self.height + seg_a) * self.length

    @property
    def exit_area(self) -> float:
        return self.exit_count * self.hole_width * self.hole_length

    @property
    def chimney_area(self) -> float:
        if self.chimney_shape == "tapered-round":
            return math.pi * (self.chimney_width / 2.0) ** 2
        return self.chimney_width * self.chimney_depth


type DowndraftFuelSolid = Solid[DowndraftFuelGeometry]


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


def _vault_segment(
    w_in: float, spring_z: float, rise: float, thickness: float, steps: int = 9
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Closed (x, z) arch ring profile extruded along Y."""
    r = (w_in**2 / 4.0 + rise**2) / (2.0 * max(0.05, rise))
    half = math.asin(min(0.99, (w_in / 2.0) / r))
    zc = spring_z + rise - r
    inner: list[tuple[float, float]] = []
    outer: list[tuple[float, float]] = []
    for k in range(steps + 1):
        a = -half + 2.0 * half * k / steps
        xi, zi = r * math.sin(a), zc + r * math.cos(a)
        inner.append((xi, zi))
        if k == 0:
            outer.append((-w_in / 2.0 - thickness, spring_z))
        elif k == steps:
            outer.append((w_in / 2.0 + thickness, spring_z))
        else:
            ro = r + thickness
            outer.append((ro * math.sin(a), zc + ro * math.cos(a)))
    return inner, outer


def _hearth_and_flues(kiln: DowndraftFuelKiln, g: DowndraftFuelGeometry) -> list[KilnPart]:
    """Hearth floor with exit holes, under-floor flues, collection box & tunnel."""
    parts: list[KilnPart] = []
    fl_mat = kiln.chamber.floor_material.text()
    ex_mat = kiln.exits.material.text()
    hw = g.width / 2.0
    ho = hw + g.battered_base_wall

    # Sub-floor slab under hearth channels
    parts.append(
        KilnPart(
            "sub-floor slab",
            "floor-backup",
            ex_mat,
            box((-ho, -g.wall, g.foundation_z), (ho, g.stack_front_y, g.pit_floor_z)),
        )
    )
    # Perforated chamber floor punctured by grid of exit holes (skipping edge points)
    holes: list[bd.Part] = []
    count_left = g.exit_count
    for iy in range(g.rows_y):
        yc = g.length * (iy + 0.5) / g.rows_y
        for ix in range(g.rows_x):
            if count_left <= 0:
                break
            xc = -hw * 0.65 + hw * 1.3 * (ix / max(1, g.rows_x - 1)) if g.rows_x > 1 else 0.0
            holes.append(
                box(
                    (xc - g.hole_width / 2.0, yc - g.hole_length / 2.0, -g.floor_thickness - 0.05),
                    (xc + g.hole_width / 2.0, yc + g.hole_length / 2.0, 0.05),
                )
            )
            count_left -= 1
    floor_slab: bd.Part = box(
        (-ho, -g.wall, -g.floor_thickness), (ho, g.length + g.back_wall_thickness, 0.0)
    )
    for h in holes:
        sub = floor_slab - h
        floor_slab = sub if isinstance(sub, bd.Part) else bd.Part(sub.solids()[0])
    parts.append(KilnPart("perforated hearth floor", "floor", fl_mat, floor_slab))

    # Longitudinal under-floor piers dividing channels (between pit_floor_z and -floor_thickness)
    n_chan = max(1, g.channel_count)
    span_x = min(g.width * 0.85, n_chan * g.flue_channel_width + (n_chan - 1) * g.flue_wall)
    pier_y1 = g.length + g.back_wall_thickness
    # Left & right outer base walls under floor slab
    ch_bounds = [(-ho, -span_x / 2.0), (span_x / 2.0, ho)]
    for pi in range(n_chan - 1):
        px = -span_x / 2.0 + span_x * (pi + 1) / n_chan
        ch_bounds.append((px - g.flue_wall / 2.0, px + g.flue_wall / 2.0))
    for idx, (x0, x1) in enumerate(ch_bounds, start=1):
        parts.append(
            KilnPart(
                f"flue pier {idx}",
                "chimney-base",
                ex_mat,
                box((x0, -g.wall, g.pit_floor_z), (x1, pier_y1, -g.floor_thickness)),
            )
        )

    # Rear connecting flue duct from back wall (pier_y1) to chimney front (g.stack_front_y)
    cw2 = g.connection_width / 2.0
    c_out = cw2 + g.flue_wall
    parts.append(
        KilnPart(
            "flue connection roof",
            "chimney-base",
            ex_mat,
            box(
                (-c_out, pier_y1, g.pit_floor_z + g.connection_height),
                (c_out, g.stack_front_y, g.pit_floor_z + g.connection_height + g.flue_wall),
            ),
        )
    )
    for tag, sx0, sx1 in (("left", -c_out, -cw2), ("right", cw2, c_out)):
        parts.append(
            KilnPart(
                f"flue connection {tag} wall",
                "chimney-base",
                ex_mat,
                box(
                    (sx0, pier_y1, g.pit_floor_z),
                    (sx1, g.stack_front_y, g.pit_floor_z + g.connection_height),
                ),
            )
        )
    return parts


def _chamber_shell_and_roof(kiln: DowndraftFuelKiln, g: DowndraftFuelGeometry) -> list[KilnPart]:
    """Side/end chamber walls (with coal/gas/oil cuts), roof/vault, steel frame & chimney."""
    parts: list[KilnPart] = []
    w_mat = kiln.chamber.material.text()
    r_mat = kiln.chamber.roof_material.text()
    fb_mat = kiln.firing_system.material.text()
    ch_mat = kiln.chimney.material.text()
    dm_mat = kiln.chimney.damper_material.text()
    gr_mat = (
        kiln.firing_system.grate_material.text() if kiln.firing_system.grate_material else fb_mat
    )
    hw = g.width / 2.0
    ho = hw + g.wall

    wall_cuts: list[bd.Part] = []
    # Door cut in front wall when specified (kato-coal, olsen-oil-drip)
    if g.door_width > 0.05 and g.door_height > 0.05 and g.mode != "oil-drip":
        wall_cuts.append(
            box(
                (-g.door_width / 2.0, -g.wall - 0.05, 0.0),
                (g.door_width / 2.0, 0.05, g.door_height),
            )
        )
    # Oil-drip front ports
    if g.mode == "oil-drip":
        for pi in range(g.fb_count):
            xc = -hw * 0.56 + hw * 1.12 * (pi / max(1, g.fb_count - 1)) if g.fb_count > 1 else 0.0
            wall_cuts.append(
                box(
                    (xc - g.port_width / 2.0, -g.wall - 0.05, 0.0),
                    (xc + g.port_width / 2.0, 0.05, g.port_height),
                )
            )
    # Gas-venturi back + front burner ports
    if g.mode == "gas-venturi":
        for yc_p in (0.0, g.length):
            y0, y1 = (
                (-g.wall - 0.05, 0.05)
                if yc_p == 0.0
                else (g.length - 0.05, g.length + g.back_wall_thickness + 0.05)
            )
            for xc in (-hw * 0.48, hw * 0.48):
                wall_cuts.append(
                    box(
                        (xc - g.port_width / 2.0, y0, 0.08),
                        (xc + g.port_width / 2.0, y1, 0.08 + g.port_height),
                    )
                )
    # Coal-sides opposite firebox throats at center length
    if g.mode == "coal-sides":
        yc_fb = g.length / 2.0
        for sx0, sx1 in (
            (-hw - g.battered_base_wall - 0.05, -hw + 0.05),
            (hw - 0.05, hw + g.battered_base_wall + 0.05),
        ):
            wall_cuts.append(
                box(
                    (sx0, yc_fb - g.fb_width / 2.0, 0.0),
                    (sx1, yc_fb + g.fb_width / 2.0, g.fb_height * 0.72),
                )
            )

    # Lower plinth band if different material (Blakebrough 15 in IFB plinth under Kaowool wall)
    p_h = min(g.plinth_height, g.height * 0.6)
    p_mat = (
        kiln.chamber.plinth_material.text() if kiln.chamber.plinth_material is not None else w_mat
    )
    base_wall_w = g.battered_base_wall

    # Side walls (left/right) with optional plinth split
    wall_z0 = p_h if (p_h > 0.02 and g.mode == "gas-venturi") else 0.0
    for tag, sx0, sx1 in (("left", -hw - g.wall, -hw), ("right", hw, hw + g.wall)):
        if wall_z0 > 0.02:
            parts.extend(
                laid.coursed_wall_parts(
                    f"{tag} base plinth",
                    "wall-backup",
                    p_mat,
                    (sx0, 0.0, 0.0),
                    (sx1, g.length, wall_z0),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                    cutters=wall_cuts,
                )
            )
        parts.extend(
            laid.coursed_wall_parts(
                f"{tag} wall",
                "wall",
                w_mat,
                (sx0, 0.0, wall_z0),
                (sx1, g.length, g.height),
                "y",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=wall_cuts,
            )
        )
        if base_wall_w > g.wall + 0.02:
            bx0, bx1 = (
                (-hw - base_wall_w, -hw - g.wall)
                if tag == "left"
                else (hw + g.wall, hw + base_wall_w)
            )
            b_cuts = list(wall_cuts)
            parts.extend(
                laid.coursed_wall_parts(
                    f"{tag} battered buttress",
                    "wall-backup",
                    fb_mat,
                    (bx0, 0.0, 0.0),
                    (bx1, g.length, g.height * 0.72),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                    cutters=b_cuts,
                )
            )

    # Front and back walls (full height including vault gable when curved)
    for tag, wy0, wy1, t_w in (
        ("front", -g.wall, 0.0, w_mat),
        ("back", g.length, g.length + g.back_wall_thickness, w_mat),
    ):
        parts.extend(
            laid.coursed_wall_parts(
                f"{tag} wall",
                "front",
                t_w,
                (-ho, wy0, 0.0),
                (ho, wy1, g.height),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=wall_cuts,
            )
        )
        if g.roof_shape != "flat":
            _, outer = _vault_segment(g.width, g.height, g.roof_rise, g.roof_thickness)
            g_poly = [(-ho, g.height), (ho, g.height), *reversed(outer)]
            for si, sub in enumerate(
                _subtract_boxes(profile(g_poly, wy0, wy1), wall_cuts), start=1
            ):
                parts.append(KilnPart(f"{tag} gable {si}", "front", w_mat, sub))

    # Bricked doorway when front door present
    if (
        g.door_width > 0.05
        and g.door_height > 0.05
        and g.mode != "oil-drip"
        and kiln.door is not None
    ):
        parts.extend(
            laid.coursed_wall_parts(
                "front bricked door",
                "door",
                kiln.door.material.text(),
                (-g.door_width / 2.0 + 0.004, -g.wall + 0.01, 0.0),
                (g.door_width / 2.0 - 0.004, -0.01, g.door_height),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )

    # Roof / vault
    if g.roof_shape == "flat":
        parts.append(
            KilnPart(
                "flat fiber roof",
                "arch",
                r_mat,
                box(
                    (-ho, -g.wall, g.height),
                    (ho, g.length + g.back_wall_thickness, g.height + g.roof_thickness),
                ),
            )
        )
    else:
        inner, outer = _vault_segment(g.width, g.height, g.roof_rise, g.roof_thickness)
        n_v = len(inner) - 1
        for k in range(n_v):
            q = [inner[k], inner[k + 1], outer[k + 1], outer[k]]
            parts.append(
                KilnPart(f"vault voussoir {k + 1}", "arch", r_mat, profile(q, 0.0, g.length))
            )

    # Firing systems (gas burners, coal fireboxes + bagwalls, or oil drip plates + bagwall)
    if g.mode == "gas-venturi":
        for bi, (xc, yc) in enumerate(
            (
                (-hw * 0.48, -g.wall),
                (hw * 0.48, -g.wall),
                (-hw * 0.48, g.length + g.back_wall_thickness),
                (hw * 0.48, g.length + g.back_wall_thickness),
            ),
            start=1,
        ):
            y_dir = -1.0 if yc < 0 else 1.0
            parts.append(
                KilnPart(
                    f"venturi burner {bi}",
                    "burner",
                    gr_mat,
                    cylinder_at((xc, yc + y_dir * 0.20, 0.14), (0.0, -y_dir, 0.0), 0.04, 0.18),
                )
            )
    elif g.mode == "coal-sides":
        yc_fb = g.length / 2.0
        fy0, fy1 = yc_fb - g.fb_width / 2.0, yc_fb + g.fb_width / 2.0
        for side, sgn in (("left", -1.0), ("right", 1.0)):
            x_in = sgn * (hw + g.battered_base_wall)
            x_out = sgn * (hw + g.battered_base_wall + g.fb_depth)
            bx0, bx1 = min(x_in, x_out), max(x_in, x_out)
            parts.append(
                KilnPart(
                    f"coal firebox {side} floor",
                    "floor",
                    fb_mat,
                    box(
                        (
                            bx0 - g.fb_wall * (1 if sgn < 0 else 0),
                            fy0 - g.fb_wall,
                            -g.below_grate - g.floor_thickness,
                        ),
                        (bx1 + g.fb_wall * (1 if sgn > 0 else 0), fy1 + g.fb_wall, -g.below_grate),
                    ),
                )
            )
            for tag, sy0, sy1 in (("front", fy0 - g.fb_wall, fy0), ("back", fy1, fy1 + g.fb_wall)):
                parts.append(
                    KilnPart(
                        f"coal firebox {side} {tag}",
                        "firebox",
                        fb_mat,
                        box((bx0, sy0, -g.below_grate), (bx1, sy1, g.fb_height)),
                    )
                )
            parts.append(
                KilnPart(
                    f"coal firebox {side} roof",
                    "firebox",
                    fb_mat,
                    box(
                        (bx0, fy0 - g.fb_wall, g.fb_height),
                        (bx1, fy1 + g.fb_wall, g.fb_height + g.fb_wall),
                    ),
                )
            )
            # Transverse grate bars across firebox depth
            n_g = max(3, g.grate_bar_count)
            for gi in range(n_g):
                xg = bx0 + (gi + 0.5) * (bx1 - bx0) / n_g
                parts.append(
                    KilnPart(
                        f"coal {side} grate {gi + 1}",
                        "grate",
                        gr_mat,
                        box(
                            (xg - g.grate_bar_size / 2.0, fy0, -g.grate_bar_size),
                            (xg + g.grate_bar_size / 2.0, fy1, 0.0),
                        ),
                    )
                )
            # Interior bagwall inside chamber opposite firebox throat
            bg_x0 = sgn * (hw - g.bagwall_gap - g.bagwall_thickness)
            bg_x1 = sgn * (hw - g.bagwall_gap)
            parts.extend(
                laid.coursed_wall_parts(
                    f"bagwall {side}",
                    "bag-wall",
                    fb_mat,
                    (min(bg_x0, bg_x1), 0.25, 0.0),
                    (max(bg_x0, bg_x1), g.length - 0.25, g.bagwall_height),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                )
            )
    else:
        # oil-drip: 3 stepped iron drip plates per front port + bagwall behind firebox band
        for pi in range(g.fb_count):
            xc = -hw * 0.56 + hw * 1.12 * (pi / max(1, g.fb_count - 1)) if g.fb_count > 1 else 0.0
            for pl in range(max(1, g.drip_plate_count)):
                z_p = 0.08 + pl * 0.11
                parts.append(
                    KilnPart(
                        f"drip plate p{pi + 1}.{pl + 1}",
                        "burner",
                        gr_mat,
                        box(
                            (xc - g.drip_plate_width / 2.0, -g.wall + 0.02, z_p),
                            (xc + g.drip_plate_width / 2.0, 0.05, z_p + 0.015),
                        ),
                    )
                )
        parts.extend(
            laid.coursed_wall_parts(
                "oil bagwall",
                "bag-wall",
                fb_mat,
                (-hw, g.fb_depth, 0.0),
                (hw, g.fb_depth + g.bagwall_thickness, g.bagwall_height),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )

    # Exterior steel frame + rolling rails if present (Blakebrough mobile envelope)
    for m in frame_steel(g):
        parts.append(KilnPart(m.name, "steel", "A36 steel", m.solid))

    # Chimney stack (square brick or tapered circular stack at g.stack_front_y)
    yc0 = g.stack_front_y
    z0_s = g.pit_floor_z
    z_top = z0_s + g.chimney_height
    if g.chimney_shape == "tapered-round":
        r0 = g.chimney_width / 2.0
        r1 = g.chimney_top_width / 2.0
        # Tapered circular lofted hollow brick chimney centered at (0, yc0 + r0 + chimney_wall)
        cy = yc0 + r0 + g.chimney_wall
        outer_cone = bd.Pos(0, cy * MM, z0_s * MM) * bd.Cone(
            (r0 + g.chimney_wall) * MM,
            (r1 + g.chimney_wall) * MM,
            g.chimney_height * MM,
            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
        )
        inner_cone = bd.Pos(0, cy * MM, (z0_s - 0.05) * MM) * bd.Cone(
            r0 * MM,
            r1 * MM,
            (g.chimney_height + 0.10) * MM,
            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
        )
        flue_hole = box(
            (-g.connection_width / 2.0, yc0 - g.flue_wall - 0.1, z0_s),
            (g.connection_width / 2.0, cy, z0_s + g.connection_height),
        )
        shaft = outer_cone - inner_cone - flue_hole
        assert isinstance(shaft, bd.Part)
        parts.append(KilnPart("tapered brick chimney", "chimney", ch_mat, shaft))
        parts.append(
            KilnPart(
                "chimney base pad",
                "chimney-base",
                ch_mat,
                cylinder_at(
                    (0.0, cy, g.foundation_z),
                    (0.0, 0.0, 1.0),
                    r0 + g.chimney_wall,
                    g.floor_thickness,
                ),
            )
        )
        # Transition duct bridging flue connection front (yc0) flush into circular shaft cylinder
        cw2 = g.connection_width / 2.0
        c_out = cw2 + g.flue_wall
        for tag, tr in (
            ("left", box((-c_out, yc0, z0_s), (-cw2, cy, z0_s + g.connection_height)) - outer_cone),
            ("right", box((cw2, yc0, z0_s), (c_out, cy, z0_s + g.connection_height)) - outer_cone),
            (
                "roof",
                box(
                    (-c_out, yc0, z0_s + g.connection_height),
                    (c_out, cy, z0_s + g.connection_height + g.flue_wall),
                )
                - outer_cone,
            ),
        ):
            assert isinstance(tr, bd.Part)
            if float(tr.volume) > 1.0:
                parts.append(KilnPart(f"chimney throat {tag}", "chimney-base", ch_mat, tr))
    else:
        cw2 = g.chimney_width / 2.0
        cw_out = cw2 + g.chimney_wall
        yc1 = yc0 + g.chimney_depth
        parts.append(
            KilnPart(
                "chimney pad",
                "chimney-base",
                ch_mat,
                box((-cw_out, yc0, g.foundation_z), (cw_out, yc1 + g.chimney_wall, z0_s)),
            )
        )
        parts.extend(
            laid.coursed_wall_parts(
                "chimney back",
                "chimney",
                ch_mat,
                (-cw_out, yc1, z0_s),
                (cw_out, yc1 + g.chimney_wall, z_top),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
        parts.extend(
            laid.coursed_wall_parts(
                "chimney front",
                "chimney",
                ch_mat,
                (-cw_out, yc0, z0_s + g.connection_height),
                (cw_out, yc0 + g.chimney_wall, z_top),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
        for tag, sx0, sx1 in (("left", -cw_out, -cw2), ("right", cw2, cw_out)):
            parts.extend(
                laid.coursed_wall_parts(
                    f"chimney {tag}",
                    "chimney",
                    ch_mat,
                    (sx0, yc0 + g.chimney_wall, z0_s),
                    (sx1, yc1, z_top),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                )
            )
            parts.append(
                KilnPart(
                    f"chimney corner {tag}",
                    "chimney-base",
                    ch_mat,
                    box((sx0, yc0, z0_s), (sx1, yc0 + g.chimney_wall, z0_s + g.connection_height)),
                )
            )
        parts.append(
            KilnPart(
                "chimney damper",
                "damper",
                dm_mat,
                box(
                    (-cw_out, yc0, z_top),
                    (cw_out, yc1 + g.chimney_wall, z_top + g.damper_thickness),
                ),
            )
        )

    # Stacked setter shelves inside active ware chamber
    sw = min(g.shelf_width, g.width * 0.72)
    sd = min(g.shelf_depth, g.length * 0.65)
    yc_set = g.length * (0.60 if g.mode == "oil-drip" else 0.50)
    ps = min(g.post_size, sw * 0.14)
    tier_h = max(0.08, (g.height * 0.78 - g.tiers * g.shelf_thickness) / g.tiers)
    z = 0.0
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
            parts.append(
                KilnPart(
                    f"setting post t{tier} #{pi}",
                    "post",
                    w_mat,
                    box(
                        (px - ps / 2.0, py - ps / 2.0, z),
                        (px + ps / 2.0, py + ps / 2.0, z + tier_h),
                    ),
                )
            )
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


def frame_steel(g: DowndraftFuelGeometry) -> tuple[Steel, ...]:
    """Angle-iron frame and rolling track rails for movable fiber-envelope downdraft kilns."""
    if not g.has_frame:
        return ()
    sec_name = "L3x3x1/4" if g.frame_post_size >= 2.5 * laid.IN else "L2x2x1/4"
    sec = angle(sec_name)
    t = sec.thickness
    ho = g.width / 2.0 + g.wall
    y_front = -g.wall
    y_back = g.length + g.back_wall_thickness
    # Start posts cleanly on top of sub-floor slab (z = pit_floor_z) so they do not intersect it.
    z0 = g.pit_floor_z
    z_top = g.roof_top_z
    tall = z_top - z0
    members: list[Steel] = [
        Member("front left post", "corner", sec, (-ho - t, y_front - t, z0), "z", tall, (1, 1)),
        Member("front right post", "corner", sec, (ho + t, y_front - t, z0), "z", tall, (-1, 1)),
        Member("back left post", "corner", sec, (-ho - t, y_back + t, z0), "z", tall, (1, -1)),
        Member("back right post", "corner", sec, (ho + t, y_back + t, z0), "z", tall, (-1, -1)),
    ]
    x_span = 2.0 * (ho + t - sec.leg)
    y_span = (y_back + t - sec.leg) - (y_front - t + sec.leg)
    if x_span > 0.05:
        members.extend(
            (
                Member(
                    "front top tie",
                    "top tie",
                    sec,
                    (-ho - t + sec.leg, y_front - t, z_top),
                    "x",
                    x_span,
                    (1, 1),
                ),
                Member(
                    "back top tie",
                    "top tie",
                    sec,
                    (-ho - t + sec.leg, y_back + t, z_top),
                    "x",
                    x_span,
                    (-1, 1),
                ),
                Member(
                    "front envelope rail",
                    "bottom tie",
                    sec,
                    (-ho - t + sec.leg, y_front, 0.0),
                    "x",
                    x_span,
                    (-1, 1),
                ),
            )
        )
    if y_span > 0.05:
        for side_name, sgn in (("left", -1), ("right", 1)):
            members.extend(
                (
                    Member(
                        f"{side_name} top tie",
                        "top tie",
                        sec,
                        (sgn * (ho + t), y_front - t + sec.leg, z_top),
                        "y",
                        y_span,
                        (-sgn, 1),
                    ),
                    Member(
                        f"{side_name} envelope rail",
                        "bottom tie",
                        sec,
                        (sgn * ho, y_front - t + sec.leg, 0.0),
                        "y",
                        y_span,
                        (sgn, 1),
                    ),
                )
            )
    # Inverted angle-iron floor rails extending ahead of the plinth for rolling the fiber hood
    rail_sec = angle("L2x2x1/4")
    rail_offset = rail_sec.leg / math.sqrt(2.0) + 0.005
    rail_len = (y_back + t) - (y_front - 0.60)
    for side_name, rx in (("left", -ho - t - rail_offset), ("right", ho + t + rail_offset)):
        members.append(
            TrackRail(
                f"{side_name} track rail",
                "track rail",
                rail_sec,
                (rx, y_front - 0.60, g.foundation_z),
                "y",
                rail_len,
            )
        )
    return tuple(members)


def build(kiln: DowndraftFuelKiln) -> DowndraftFuelSolid:
    """Build OpenCascade brick-by-brick solid for a rectangular downdraft kiln."""
    g = DowndraftFuelGeometry.of(kiln)
    parts: list[KilnPart] = [
        *_hearth_and_flues(kiln, g),
        *_chamber_shell_and_roof(kiln, g),
    ]
    return Solid(g, tuple(parts))
