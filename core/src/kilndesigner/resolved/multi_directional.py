"""Brick-by-brick OpenCascade crossing twin-vault multi-directional wood kilns."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import build123d as bd
from pydantic import Field

from kilndesigner.resolved import laid
from kilndesigner.resolved.groundhog import WoodFire
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.solid import MM, KilnPart, Solid, along_profile, box, profile

N_ARCH = 9


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class MultiFireZone(Strict):
    size: Value  # square interior zone width == length
    wall_height: Value
    crown_height: Value
    wall: Value
    roof_thickness: Value
    floor_thickness: Value
    material: Value
    roof_material: Value
    floor_material: Value
    bank_material: Value | None = None


class MultiFirebox(Strict):
    anagama_length: Value
    anagama_width: Value
    groundhog_side: Value  # "right" | "left"
    groundhog_length: Value
    groundhog_width: Value
    below_grate: Value
    grate_bar_size: Value
    wall: Value
    door_width: Value
    door_height: Value
    stoke_width: Value
    stoke_height: Value
    air_width: Value
    air_height: Value
    material: Value
    grate_material: Value
    door_material: Value


class MultiChimneys(Strict):
    height: Value
    anagama_width: Value
    anagama_depth: Value
    groundhog_width: Value
    groundhog_depth: Value
    groundhog_flue_count: Value
    groundhog_exit_count: Value
    wall: Value
    damper_thickness: Value
    material: Value
    damper_material: Value


class MultiSetting(Strict):
    shelf_width: Value
    shelf_depth: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value


class MultiShell(Strict):
    brick_emissivity: Value


class MultiPrinted(Strict):
    zone_size: Value | None = None
    crown_height: Value | None = None
    anagama_chimney_width: Value | None = None
    groundhog_exit_count: Value | None = None


class MultiDirectionalKiln(Resolved):
    """Crossing twin-vault multi-directional wood kiln (Church Skælskør, Fireworks Edmonton)."""

    kind: Literal["multi-directional"]
    brick: BrickModule
    zone: MultiFireZone
    firebox: MultiFirebox
    chimneys: MultiChimneys
    setting: MultiSetting
    fire: WoodFire
    shell: MultiShell
    load: Load
    site: Site
    rating: Rating
    printed: MultiPrinted = Field(default_factory=MultiPrinted)


@dataclass(frozen=True)
class MultiDirectionalGeometry:
    brick_length: float
    brick_width: float
    brick_thickness: float
    size: float
    wall_height: float
    crown_height: float
    wall: float
    roof_thickness: float
    floor_thickness: float
    has_bank: bool
    ana_fb_length: float
    ana_fb_width: float
    gh_side: Literal["right", "left"]
    gh_fb_length: float
    gh_fb_width: float
    below_grate: float
    grate_bar_size: float
    fb_wall: float
    door_width: float
    door_height: float
    stoke_width: float
    stoke_height: float
    air_width: float
    air_height: float
    chimney_height: float
    ana_ch_width: float
    ana_ch_depth: float
    gh_ch_width: float
    gh_ch_depth: float
    gh_flue_count: int
    gh_exit_count: int
    chimney_wall: float
    damper_thickness: float
    shelf_width: float
    shelf_depth: float
    shelf_thickness: float
    tiers: int
    post_size: float

    @classmethod
    def of(cls, kiln: MultiDirectionalKiln) -> MultiDirectionalGeometry:
        b, z, fb, ch, st = kiln.brick, kiln.zone, kiln.firebox, kiln.chimneys, kiln.setting
        gs = fb.groundhog_side.text()
        if gs not in ("right", "left"):
            raise ValueError(f"firebox.groundhog_side must be 'right' or 'left'; got {gs!r}")
        gh_side: Literal["right", "left"] = "right" if gs == "right" else "left"
        g = cls(
            brick_length=b.length.metres(),
            brick_width=b.width.metres(),
            brick_thickness=b.thickness.metres(),
            size=z.size.metres(),
            wall_height=z.wall_height.metres(),
            crown_height=z.crown_height.metres(),
            wall=z.wall.metres(),
            roof_thickness=z.roof_thickness.metres(),
            floor_thickness=z.floor_thickness.metres(),
            has_bank=z.bank_material is not None,
            ana_fb_length=fb.anagama_length.metres(),
            ana_fb_width=fb.anagama_width.metres(),
            gh_side=gh_side,
            gh_fb_length=fb.groundhog_length.metres(),
            gh_fb_width=fb.groundhog_width.metres(),
            below_grate=fb.below_grate.metres(),
            grate_bar_size=fb.grate_bar_size.metres(),
            fb_wall=fb.wall.metres(),
            door_width=fb.door_width.metres(),
            door_height=fb.door_height.metres(),
            stoke_width=fb.stoke_width.metres(),
            stoke_height=fb.stoke_height.metres(),
            air_width=fb.air_width.metres(),
            air_height=fb.air_height.metres(),
            chimney_height=ch.height.metres(),
            ana_ch_width=ch.anagama_width.metres(),
            ana_ch_depth=ch.anagama_depth.metres(),
            gh_ch_width=ch.groundhog_width.metres(),
            gh_ch_depth=ch.groundhog_depth.metres(),
            gh_flue_count=ch.groundhog_flue_count.count(),
            gh_exit_count=ch.groundhog_exit_count.count(),
            chimney_wall=ch.wall.metres(),
            damper_thickness=ch.damper_thickness.metres(),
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
                self.size,
                self.wall_height,
                self.crown_height,
                self.wall,
                self.roof_thickness,
                self.floor_thickness,
            )
            <= 0
        ):
            raise ValueError("fire zone dimensions must be positive")
        if self.crown_height <= self.wall_height + 0.05:
            raise ValueError("crown_height must sit above springing wall_height")
        if (
            min(
                self.ana_fb_length,
                self.ana_fb_width,
                self.gh_fb_length,
                self.gh_fb_width,
                self.below_grate,
                self.grate_bar_size,
                self.fb_wall,
            )
            <= 0
        ):
            raise ValueError("firebox dimensions must be positive")
        if (
            min(
                self.door_width,
                self.door_height,
                self.stoke_width,
                self.stoke_height,
                self.air_width,
                self.air_height,
            )
            <= 0
        ):
            raise ValueError("firebox door, stoke & air dimensions must be positive")
        if (
            self.gh_flue_count < 1
            or self.gh_exit_count < 1
            or min(
                self.chimney_height,
                self.ana_ch_width,
                self.ana_ch_depth,
                self.gh_ch_width,
                self.gh_ch_depth,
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
    def hw(self) -> float:
        return self.size / 2.0

    @property
    def ho(self) -> float:
        return self.hw + self.wall

    @property
    def min_x(self) -> float:
        gh_ext = (
            self.gh_fb_length + self.fb_wall
            if self.gh_side == "left"
            else self.gh_ch_depth + self.chimney_wall
        )
        ch_ext = (
            self.gh_ch_depth + self.chimney_wall
            if self.gh_side == "left"
            else self.gh_fb_length + self.fb_wall
        )
        _ = ch_ext
        return -self.ho - gh_ext

    @property
    def max_x(self) -> float:
        ext = (
            self.gh_fb_length + self.fb_wall
            if self.gh_side == "right"
            else self.gh_ch_depth + self.chimney_wall
        )
        return self.ho + ext

    @property
    def min_y(self) -> float:
        return -self.ho - self.ana_fb_length - self.fb_wall

    @property
    def max_y(self) -> float:
        return self.ho + self.ana_ch_depth + self.chimney_wall

    @property
    def min_z(self) -> float:
        return -self.below_grate - self.floor_thickness

    @property
    def top_z(self) -> float:
        return max(
            self.crown_height + self.roof_thickness, self.chimney_height + self.damper_thickness
        )

    @property
    def chamber_volume(self) -> float:
        rise = self.crown_height - self.wall_height
        return (self.size * self.wall_height + math.pi * 0.25 * self.size * rise) * self.size * 0.85

    @property
    def anagama_exit_area(self) -> float:
        return self.ana_ch_width * self.ana_ch_depth

    @property
    def groundhog_exit_area(self) -> float:
        return self.gh_ch_width * self.gh_ch_depth

    @property
    def total_grate_area(self) -> float:
        return self.ana_fb_length * 0.35 + self.gh_fb_length * 0.35


type MultiDirectionalSolid = Solid[MultiDirectionalGeometry]


def _vault_ring_pts(
    span: float, wall_h: float, rise: float, thick: float
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    hw = span / 2.0
    r = (hw * hw + rise * rise) / (2.0 * max(0.05, rise))
    half = math.asin(min(0.99, hw / r))
    zc = wall_h + rise - r
    in_p: list[tuple[float, float]] = []
    out_p: list[tuple[float, float]] = []
    for k in range(N_ARCH + 1):
        a = -half + 2.0 * half * k / N_ARCH
        in_p.append((r * math.sin(a), zc + r * math.cos(a)))
        if k == 0:
            out_p.append((-hw - thick, wall_h))
        elif k == N_ARCH:
            out_p.append((hw + thick, wall_h))
        else:
            ro = r + thick
            out_p.append((ro * math.sin(a), zc + ro * math.cos(a)))
    return in_p, out_p


def _wedge(pts_xy: list[tuple[float, float]], z0: float, z1: float) -> bd.Part:
    solid = bd.Pos(0, 0, z0 * MM) * bd.extrude(
        bd.make_face(bd.Polyline(*[(x * MM, y * MM) for x, y in pts_xy], close=True)),
        amount=(z1 - z0) * MM,
    )
    assert isinstance(solid, bd.Part)
    return solid


def build(kiln: MultiDirectionalKiln) -> MultiDirectionalSolid:
    """Build OpenCascade brick-by-brick solid of twin-vault multi-directional wood kiln."""
    g = MultiDirectionalGeometry.of(kiln)
    parts: list[KilnPart] = []
    w_mat = kiln.zone.material.text()
    r_mat = kiln.zone.roof_material.text()
    fl_mat = kiln.zone.floor_material.text()
    fb_mat = kiln.firebox.material.text()
    gr_mat = kiln.firebox.grate_material.text()
    d_mat = kiln.firebox.door_material.text()
    ch_mat = kiln.chimneys.material.text()
    dm_mat = kiln.chimneys.damper_material.text()
    hw, ho = g.hw, g.ho

    # 1. Central fire-zone floor
    parts.append(
        KilnPart(
            "fire-zone floor",
            "floor",
            fl_mat,
            box((-ho, -ho, -g.floor_thickness), (ho, ho, 0.0)),
        )
    )

    # 2. Perimeter wall cuts: anagama FB (-Y), stack (+Y), groundhog FB (±X), exits (∓X)
    gh_fb_sgn = 1.0 if g.gh_side == "right" else -1.0
    gh_ch_sgn = -gh_fb_sgn
    wall_cuts: list[bd.Part] = [
        # Anagama FB mouth (-Y)
        box(
            (-g.ana_fb_width / 2.0, -ho - 0.05, 0.0),
            (g.ana_fb_width / 2.0, -hw + 0.05, g.wall_height * 0.85),
        ),
        # Anagama rear chimney throat (+Y)
        box(
            (-g.ana_ch_width / 2.0, hw - 0.05, 0.0),
            (g.ana_ch_width / 2.0, ho + 0.05, g.wall_height * 0.72),
        ),
        # Groundhog FB throat (±X)
        box(
            (min(gh_fb_sgn * hw, gh_fb_sgn * ho) - 0.05, -g.gh_fb_width / 2.0, 0.0),
            (max(gh_fb_sgn * hw, gh_fb_sgn * ho) + 0.05, g.gh_fb_width / 2.0, g.wall_height * 0.85),
        ),
    ]
    # Groundhog multi-flue exits (∓X)
    ew = (g.gh_ch_width / max(1, g.gh_exit_count)) * 0.6
    for ei in range(g.gh_exit_count):
        ye = -g.gh_ch_width / 2.0 + g.gh_ch_width * (ei + 0.5) / g.gh_exit_count
        wall_cuts.append(
            box(
                (min(gh_ch_sgn * hw, gh_ch_sgn * ho) - 0.05, ye - ew / 2.0, 0.0),
                (max(gh_ch_sgn * hw, gh_ch_sgn * ho) + 0.05, ye + ew / 2.0, g.wall_height * 0.62),
            )
        )

    wall_specs: tuple[
        tuple[str, tuple[float, float, float], tuple[float, float, float], laid.Axis], ...
    ] = (
        ("south", (-ho, -ho, 0.0), (ho, -hw, g.wall_height), "x"),
        ("north", (-ho, hw, 0.0), (ho, ho, g.wall_height), "x"),
        ("west", (-ho, -hw, 0.0), (-hw, hw, g.wall_height), "y"),
        ("east", (hw, -hw, 0.0), (ho, hw, g.wall_height), "y"),
    )
    for tag, p0, p1, axis in wall_specs:
        parts.extend(
            laid.coursed_wall_parts(
                f"zone {tag} wall",
                "wall",
                w_mat,
                p0,
                p1,
                axis,
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=wall_cuts,
            )
        )

    # 3. Watertight Crossing Groin Vault (4 diagonal quadrants meeting cleanly along x = ±y)
    rise = g.crown_height - g.wall_height
    in_p, out_p = _vault_ring_pts(g.size, g.wall_height, rise, g.roof_thickness)
    z_clip0, z_clip1 = g.wall_height - 0.05, g.crown_height + g.roof_thickness + 0.1
    quads = (
        ("S", [(0.0, 0.0), (-ho, -ho), (ho, -ho)], "along_y"),
        ("N", [(0.0, 0.0), (ho, ho), (-ho, ho)], "along_y"),
        ("W", [(0.0, 0.0), (-ho, ho), (-ho, -ho)], "along_x"),
        ("E", [(0.0, 0.0), (ho, -ho), (ho, ho)], "along_x"),
    )
    for q_tag, tri, ori in quads:
        w = _wedge(tri, z_clip0, z_clip1)
        for k in range(N_ARCH):
            q = [in_p[k], in_p[k + 1], out_p[k + 1], out_p[k]]
            strip = profile(q, -ho, ho) if ori == "along_y" else along_profile(q, -ho, ho)
            inter = strip & w
            for sol in inter.solids():
                part = bd.Part() + sol
                assert isinstance(part, bd.Part)
                parts.append(KilnPart(f"groin vault {q_tag} v{k + 1}", "arch", r_mat, part))
    # Seal the 4 arched tympanum lunettes above perimeter walls up to each groin vault soffit
    tymp_pts = list(reversed(in_p))
    parts.append(KilnPart("south tympanum wall", "front", w_mat, profile(tymp_pts, -ho, -hw)))
    parts.append(KilnPart("north tympanum wall", "front", w_mat, profile(tymp_pts, hw, ho)))
    parts.append(KilnPart("west tympanum wall", "front", w_mat, along_profile(tymp_pts, -ho, -hw)))
    parts.append(KilnPart("east tympanum wall", "front", w_mat, along_profile(tymp_pts, hw, ho)))

    # 4. Anagama Firebox (-Y direction, y in [-ho - ana_fb_length - fb_wall .. -ho])
    ay1 = -ho
    ay0 = ay1 - g.ana_fb_length
    ahw = g.ana_fb_width / 2.0
    aho = ahw + g.fb_wall
    parts.append(
        KilnPart(
            "anagama firebox floor",
            "floor",
            fb_mat,
            box((-aho, ay0 - g.fb_wall, g.min_z), (aho, ay1, -g.below_grate)),
        )
    )
    for tag, x0, x1 in (("left", -aho, -ahw), ("right", ahw, aho)):
        parts.extend(
            laid.coursed_wall_parts(
                f"anagama fb {tag}",
                "firebox",
                fb_mat,
                (x0, ay0, -g.below_grate),
                (x1, ay1, g.wall_height * 0.85),
                "y",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
    parts.append(
        KilnPart(
            "anagama fb roof",
            "firebox",
            fb_mat,
            box((-aho, ay0, g.wall_height * 0.85), (aho, ay1, g.wall_height)),
        )
    )
    # Bricked door front closing anagama FB with stoke + pit cuts
    a_cuts = [
        box(
            (-g.stoke_width / 2.0, ay0 - g.fb_wall - 0.05, 0.02),
            (g.stoke_width / 2.0, ay0 + 0.05, 0.02 + g.stoke_height),
        ),
        box(
            (-g.air_width / 2.0, ay0 - g.fb_wall - 0.05, -g.below_grate + 0.02),
            (g.air_width / 2.0, ay0 + 0.05, -g.below_grate + 0.02 + g.air_height),
        ),
    ]
    parts.extend(
        laid.coursed_wall_parts(
            "anagama fb door",
            "door",
            d_mat,
            (-aho, ay0 - g.fb_wall, -g.below_grate),
            (aho, ay0, g.wall_height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=a_cuts,
        )
    )
    n_ag = max(3, round(g.ana_fb_length / 0.14))
    for bi in range(n_ag):
        yg = ay0 + (bi + 0.5) * g.ana_fb_length / n_ag
        parts.append(
            KilnPart(
                f"anagama grate {bi + 1}",
                "grate",
                gr_mat,
                box(
                    (-ahw, yg - g.grate_bar_size / 2.0, -g.grate_bar_size),
                    (ahw, yg + g.grate_bar_size / 2.0, 0.0),
                ),
            )
        )

    # 5. Groundhog Firebox (along X on gh_side)
    gx_in = gh_fb_sgn * ho
    gx_out = gh_fb_sgn * (ho + g.gh_fb_length)
    gx0, gx1 = min(gx_in, gx_out), max(gx_in, gx_out)
    ghw = g.gh_fb_width / 2.0
    gho = ghw + g.fb_wall
    gfx_door0 = gx1 if gh_fb_sgn > 0 else gx0 - g.fb_wall
    gfx_door1 = gx1 + g.fb_wall if gh_fb_sgn > 0 else gx0
    parts.append(
        KilnPart(
            "groundhog fb floor",
            "floor",
            fb_mat,
            box((min(gx0, gfx_door0), -gho, g.min_z), (max(gx1, gfx_door1), gho, -g.below_grate)),
        )
    )
    for tag, y0, y1 in (("front", -gho, -ghw), ("back", ghw, gho)):
        parts.extend(
            laid.coursed_wall_parts(
                f"groundhog fb {tag}",
                "firebox",
                fb_mat,
                (gx0, y0, -g.below_grate),
                (gx1, y1, g.wall_height * 0.85),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
    parts.append(
        KilnPart(
            "groundhog fb roof",
            "firebox",
            fb_mat,
            box((gx0, -gho, g.wall_height * 0.85), (gx1, gho, g.wall_height)),
        )
    )
    g_cuts = [
        box(
            (gfx_door0 - 0.05, -g.stoke_width / 2.0, 0.02),
            (gfx_door1 + 0.05, g.stoke_width / 2.0, 0.02 + g.stoke_height),
        ),
        box(
            (gfx_door0 - 0.05, -g.air_width / 2.0, -g.below_grate + 0.02),
            (gfx_door1 + 0.05, g.air_width / 2.0, -g.below_grate + 0.02 + g.air_height),
        ),
    ]
    parts.extend(
        laid.coursed_wall_parts(
            "groundhog fb door",
            "door",
            d_mat,
            (gfx_door0, -gho, -g.below_grate),
            (gfx_door1, gho, g.wall_height),
            "y",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=g_cuts,
        )
    )
    n_gg = max(3, round(g.gh_fb_length / 0.14))
    for bi in range(n_gg):
        xg = gx0 + (bi + 0.5) * g.gh_fb_length / n_gg
        parts.append(
            KilnPart(
                f"groundhog grate {bi + 1}",
                "grate",
                gr_mat,
                box(
                    (xg - g.grate_bar_size / 2.0, -ghw, -g.grate_bar_size),
                    (xg + g.grate_bar_size / 2.0, ghw, 0.0),
                ),
            )
        )

    # 6. Anagama Rear Chimney (+Y at y = ho .. ho + ana_ch_depth + chimney_wall)
    cw2 = g.ana_ch_width / 2.0
    cwo = cw2 + g.chimney_wall
    cy0 = ho
    cy1 = cy0 + g.ana_ch_depth
    parts.append(
        KilnPart(
            "anagama stack base",
            "chimney-base",
            ch_mat,
            box((-cwo, cy0, -g.floor_thickness), (cwo, cy1 + g.chimney_wall, 0.0)),
        )
    )
    parts.extend(
        laid.coursed_wall_parts(
            "anagama chimney back",
            "chimney",
            ch_mat,
            (-cwo, cy1, 0.0),
            (cwo, cy1 + g.chimney_wall, g.chimney_height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
        )
    )
    parts.extend(
        laid.coursed_wall_parts(
            "anagama chimney front",
            "chimney",
            ch_mat,
            (-cwo, cy0, g.wall_height * 0.72),
            (cwo, cy0 + g.chimney_wall, g.chimney_height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
        )
    )
    for tag, sx0, sx1 in (("left", -cwo, -cw2), ("right", cw2, cwo)):
        parts.extend(
            laid.coursed_wall_parts(
                f"anagama chimney {tag}",
                "chimney",
                ch_mat,
                (sx0, cy0 + g.chimney_wall, 0.0),
                (sx1, cy1, g.chimney_height),
                "y",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
        parts.append(
            KilnPart(
                f"anagama corner {tag}",
                "chimney-base",
                ch_mat,
                box((sx0, cy0, 0.0), (sx1, cy0 + g.chimney_wall, g.wall_height * 0.72)),
            )
        )
    parts.append(
        KilnPart(
            "anagama damper",
            "damper",
            dm_mat,
            box(
                (-cwo, cy0, g.chimney_height),
                (cwo, cy1 + g.chimney_wall, g.chimney_height + g.damper_thickness),
            ),
        )
    )

    # 7. Groundhog 3-flue Divided Chimney (along X on -gh_side)
    cx_in = gh_ch_sgn * ho
    cx_inner_end = gh_ch_sgn * (ho + g.chimney_wall)
    cx_out = gh_ch_sgn * (ho + g.gh_ch_depth)
    cx_w = gh_ch_sgn * (ho + g.gh_ch_depth + g.chimney_wall)
    gcx0, gcx1 = min(cx_inner_end, cx_out), max(cx_inner_end, cx_out)
    gback0, gback1 = min(cx_out, cx_w), max(cx_out, cx_w)
    gfront0, gfront1 = min(cx_in, cx_inner_end), max(cx_in, cx_inner_end)
    gcw2 = g.gh_ch_width / 2.0
    gcwo = gcw2 + g.chimney_wall
    parts.append(
        KilnPart(
            "groundhog stack base",
            "chimney-base",
            ch_mat,
            box(
                (min(gfront0, gback0), -gcwo, -g.floor_thickness), (max(gfront1, gback1), gcwo, 0.0)
            ),
        )
    )
    parts.extend(
        laid.coursed_wall_parts(
            "groundhog chimney outer",
            "chimney",
            ch_mat,
            (gback0, -gcwo, 0.0),
            (gback1, gcwo, g.chimney_height),
            "y",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
        )
    )
    parts.extend(
        laid.coursed_wall_parts(
            "groundhog chimney inner",
            "chimney",
            ch_mat,
            (gfront0, -gcwo, g.wall_height * 0.62),
            (gfront1, gcwo, g.chimney_height),
            "y",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
        )
    )
    for tag, sy0, sy1 in (("south", -gcwo, -gcw2), ("north", gcw2, gcwo)):
        parts.extend(
            laid.coursed_wall_parts(
                f"groundhog chimney {tag}",
                "chimney",
                ch_mat,
                (gcx0, sy0, 0.0),
                (gcx1, sy1, g.chimney_height),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
            )
        )
        parts.append(
            KilnPart(
                f"groundhog corner {tag}",
                "chimney-base",
                ch_mat,
                box((gfront0, sy0, 0.0), (gfront1, sy1, g.wall_height * 0.62)),
            )
        )
    # Internal flue dividers creating 3 independent damper-steered flues
    for di in range(1, g.gh_flue_count):
        yd = -gcw2 + g.gh_ch_width * di / g.gh_flue_count
        parts.append(
            KilnPart(
                f"groundhog flue divider {di}",
                "chimney",
                ch_mat,
                box((gcx0, yd - 0.04, 0.0), (gcx1, yd + 0.04, g.chimney_height)),
            )
        )
    parts.append(
        KilnPart(
            "groundhog damper",
            "damper",
            dm_mat,
            box(
                (min(gfront0, gback0), -gcwo, g.chimney_height),
                (max(gfront1, gback1), gcwo, g.chimney_height + g.damper_thickness),
            ),
        )
    )

    # 8. Setting stacks in center fire zone
    sw = min(g.shelf_width, g.size * 0.62)
    sd = min(g.shelf_depth, g.size * 0.62)
    ps = min(g.post_size, sw * 0.14)
    tier_h = max(0.08, (g.wall_height * 0.78 - g.tiers * g.shelf_thickness) / g.tiers)
    z = 0.0
    for tier in range(1, g.tiers + 1):
        for pi, (px, py) in enumerate(
            (
                (-sw / 2.0 + ps / 2.0, -sd / 2.0 + ps / 2.0),
                (sw / 2.0 - ps / 2.0, -sd / 2.0 + ps / 2.0),
                (-sw / 2.0 + ps / 2.0, sd / 2.0 - ps / 2.0),
                (sw / 2.0 - ps / 2.0, sd / 2.0 - ps / 2.0),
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
                fl_mat,
                box(
                    (-sw / 2.0, -sd / 2.0, z + tier_h),
                    (sw / 2.0, sd / 2.0, z + tier_h + g.shelf_thickness),
                ),
            )
        )
        z += tier_h + g.shelf_thickness

    return Solid(g, tuple(parts))
