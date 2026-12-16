"""Kei Fujiwara's Bizen kiln (Olsen, The Kiln Book, 4th ed., pp.99-105, Figs. 4-51..4-59).

Cross-draft tunnel-chamber pottery kiln built on a hillside: a tapered, ground-springing
boat-nose firebox (``dogi``) with level front third and stepped shelving incline, a constricted
``himitsu`` ("secret chamber") behind an 8-flue inlet wall, an enlarged vaulted ``1st chamber``
(``ichi no ma``) with side ``himichi`` firing trough and ``takiguchi``, a lower ``kedo`` chamber,
a converging 3 ft 6 in horizontal collector flue with damper, and a tall 25 ft round chimney.

Design 3 coordinate frame (SI metres internally):
    ``+x`` right side (where all right-side ``mempo ana``, doors & ``takiguchi`` sit),
    ``-x`` left side, ``+y`` draft direction from dogi front outer nose to chimney rear,
    ``+z`` vertical up from ``0`` at the dogi front threshold base.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import build123d as bd

from kilndesigner.resolved import laid
from kilndesigner.resolved.model import Load, Resolved, Strict, Value
from kilndesigner.resolved.solid import (
    MM,
    AsymmetricArch,
    KilnPart,
    Solid,
    along_profile,
    box,
    cylinder_at,
    prism,
    profile,
)

FLOOR_KIND = "floor"
FIREBOX_KIND = "firebox"
PORT_KIND = "port-block"
WALL_KIND = "wall"
DOOR_KIND = "door"
ARCH_KIND = "arch"
PLUG_KIND = "plug"
SHELF_KIND = "shelf"
POST_KIND = "post"
CHIMNEY_KIND = "chimney"
CHIMNEY_BASE_KIND = "chimney-base"
CAP_KIND = "cap"
DAMPER_KIND = "damper"
HILL_KIND = "hillside"
OVERCOAT_KIND = "overcoat"
FILL_MAT = "clay-straw-earth-overcoat"
OVERCOAT_MAT = "clay-straw-earth-overcoat"
DAMPER_MAT = "firebrick-medium-duty-smithfield"

MIN_PIECE_M3 = 1e-6


def _as_parts(res: object) -> list[bd.Part]:
    """Convert build123d boolean results into non-trivial ``bd.Part``s."""
    items: Sequence[object] = res.solids() if isinstance(res, bd.Compound) else (res,)
    out: list[bd.Part] = []
    for item in items:
        if isinstance(item, bd.Solid) and item.volume / MM**3 > MIN_PIECE_M3:
            if isinstance(item, bd.Part):
                out.append(item)
            else:
                wrapped = bd.Part() + item
                assert isinstance(wrapped, bd.Part)
                out.append(wrapped)
    return out


def _cut_solid(part: bd.Part, cutters: Sequence[bd.Part] | bd.Part) -> list[bd.Part]:
    """Subtract one or more ``cutters`` from ``part``, skipping disjoint boxes."""
    cuts = (cutters,) if isinstance(cutters, bd.Part) else cutters
    current = [part] if part.volume / MM**3 > MIN_PIECE_M3 else []
    for cutter in cuts:
        pb = cutter.bounding_box()
        nxt: list[bd.Part] = []
        for p in current:
            pa = p.bounding_box()
            if any(
                getattr(pa.max, ax) <= getattr(pb.min, ax) + 1e-4
                or getattr(pb.max, ax) <= getattr(pa.min, ax) + 1e-4
                for ax in ("X", "Y", "Z")
            ):
                nxt.append(p)
            else:
                nxt.extend(_as_parts(p - cutter))
        current = nxt
    return current


def _common_parts(part: bd.Part, mask: bd.Part) -> list[bd.Part]:
    """Intersect ``part`` with ``mask``, filtering dust fragments."""
    pa, pb = part.bounding_box(), mask.bounding_box()
    if any(
        getattr(pa.max, ax) <= getattr(pb.min, ax) + 1e-4
        or getattr(pb.max, ax) <= getattr(pa.min, ax) + 1e-4
        for ax in ("X", "Y", "Z")
    ):
        return []
    return _as_parts(part & mask)


def _laid_parts(
    bricks: list[laid.Brick],
    kind: str,
    cutters: tuple[bd.Part, ...] = (),
) -> list[KilnPart]:
    """Convert laid bricks into ``KilnPart`` solids, subtracting optional port cutters."""
    built = laid.parts(bricks)
    if not cutters:
        return [KilnPart(p.name, kind, p.material, p.solid) for p in built]
    out: list[KilnPart] = []
    for p in built:
        pieces_out = _cut_solid(p.solid, cutters)
        if len(pieces_out) == 1:
            out.append(KilnPart(p.name, kind, p.material, pieces_out[0]))
        else:
            for idx, sol in enumerate(pieces_out, start=1):
                out.append(KilnPart(f"{p.name}#{idx}", kind, p.material, sol))
    return out


class BrickModule(Strict):
    """Refractory brick module used in walls, pier cross-walls, and arches."""

    length: Value
    width: Value
    thickness: Value


class BizenDogi(Strict):
    """Boat-nosed ground-springing fire mouth (dogi) with stepped interior shelving."""

    outer_length: Value
    front_wall: Value
    front_width: Value
    back_width: Value
    crown: Value
    front_crown: Value
    back_crown: Value
    hearth_length: Value
    door_width: Value
    door_height: Value
    door_brick: Value
    air_width: Value
    air_height: Value
    lintel: Value
    fire_width: Value
    fire_height: Value
    mempo_size: Value
    spy_diameter: Value
    step_tiers: Value
    material: Value


class BizenHimitsu(Strict):
    """Secret chamber (himitsu) between entrance pier wall and 5-flue exit wall."""

    wall_in: Value
    in_flue_count: Value
    in_flue_width: Value
    in_flue_height: Value
    length: Value
    height: Value
    roof_thickness: Value
    hatch_width: Value
    hatch_height: Value
    wall_out: Value
    out_flue_count: Value
    out_flue_width: Value
    out_flue_height: Value
    material: Value


class BizenChambers(Strict):
    """Stepped 1st chamber (ichi no ma) and kedo chamber with right-side doors & ports."""

    ch1_width: Value
    ch1_length: Value
    ch1_floor: Value
    ch1_springing: Value
    ch1_crown: Value
    ch1_door_width: Value
    ch1_door_height: Value
    ch1_door_offset: Value
    ch1_takiguchi_diameter: Value
    ch1_takiguchi_height: Value
    ch1_takiguchi_offset: Value
    ch1_spy_width: Value
    ch1_spy_height: Value
    ch1_spy_height_up: Value
    ch1_spy_offset: Value
    wall_between: Value
    mid_flue_count: Value
    mid_flue_width: Value
    mid_flue_height: Value
    kedo_width: Value
    kedo_length: Value
    kedo_step: Value
    kedo_springing: Value
    kedo_crown: Value
    kedo_door_width: Value
    kedo_door_height: Value
    kedo_door_offset: Value
    kedo_takiguchi_diameter: Value
    kedo_takiguchi_height: Value
    kedo_takiguchi_offset: Value
    kedo_spy_width: Value
    kedo_spy_height: Value
    kedo_spy_height_up: Value
    kedo_spy_offset: Value
    wall_thickness: Value
    arch_thickness: Value
    floor_thickness: Value
    door_brick: Value
    door_arch: Value
    material: Value
    door_material: Value


class BizenStack(Strict):
    """Kedo exit wall and 3 ft 6 in converging collector flue with damper slot."""

    wall_exit: Value
    exit_flue_count: Value
    exit_flue_width: Value
    exit_flue_height: Value
    length: Value
    throat_height: Value
    roof_thickness: Value
    damper_offset: Value
    damper_thickness: Value
    damper_height: Value
    material: Value


class BizenChimney(Strict):
    """Round masonry chimney rising 25 ft above 1st chamber floor."""

    bore_diameter: Value
    wall_thickness: Value
    base_width: Value
    base_height: Value
    top_above_ch1: Value
    material: Value


class BizenOvercoat(Strict):
    """Clay-straw-earth plaster overcoat and transient hillside earth conduction age."""

    thickness: Value
    ground_hours: Value
    material: Value


class BizenSetting(Strict):
    """Interior kiln furniture, dogi step shelves, and ch1 himichi trough setback."""

    shelf_length: Value
    shelf_width: Value
    shelf_thickness: Value
    post_size: Value
    himichi_width: Value
    post_material: Value
    shelf_material: Value


class BizenFire(Strict):
    """Seven-day wood firing fuel and atmosphere schedule."""

    moisture: Value
    heating_value: Value
    air_ratio: Value
    reducing_ratio: Value
    reduce_from: Value
    climb: Value


class BizenShell(Strict):
    """Outside masonry emissivity."""

    brick_emissivity: Value


class BizenSite(Strict):
    """Ambient site baseline."""

    ambient: Value


class BizenRating(Strict):
    """Firing cone and target ware temperature."""

    cone: Value
    temperature: Value


class BizenPrinted(Strict):
    """Printed book figures verified against computed geometry (never used as inputs)."""

    dogi_length: Value | None = None
    dogi_width: Value | None = None
    dogi_crown: Value | None = None
    himitsu_wall: Value | None = None
    himitsu_length: Value | None = None
    himitsu_height: Value | None = None
    ch1_length: Value | None = None
    ch1_crown: Value | None = None
    kedo_length: Value | None = None
    kedo_crown: Value | None = None
    stack_length: Value | None = None
    chimney_height: Value | None = None
    chimney_bore: Value | None = None


class BizenKiln(Resolved):
    """Complete resolved model of a Fujiwara-style Bizen cross-draft kiln."""

    kind: Literal["bizen"]
    brick: BrickModule
    dogi: BizenDogi
    himitsu: BizenHimitsu
    chambers: BizenChambers
    stack: BizenStack
    chimney: BizenChimney
    overcoat: BizenOvercoat
    setting: BizenSetting
    fire: BizenFire
    load: Load
    shell: BizenShell
    site: BizenSite
    rating: BizenRating
    printed: BizenPrinted = BizenPrinted()


@dataclass(frozen=True)
class BizenGeometry:
    """Validated SI-metre geometry and analytical envelopes of a Bizen kiln."""

    brick_length: float
    brick_width: float
    brick_thickness: float
    wall_thickness: float
    arch_thickness: float
    floor_thickness: float
    overcoat: float

    # Dogi
    dogi_outer_length: float
    dogi_front_wall: float
    dogi_front_width: float
    dogi_back_width: float
    dogi_crown: float
    dogi_front_crown: float
    dogi_back_crown: float
    dogi_hearth_length: float
    dogi_door_width: float
    dogi_door_height: float
    dogi_door_brick: float
    air_width: float
    air_height: float
    lintel: float
    fire_width: float
    fire_height: float
    mempo_size: float
    spy_diameter: float
    step_tiers: int

    # Himitsu
    wall_in: float
    in_flue_count: int
    in_flue_width: float
    in_flue_height: float
    himitsu_length: float
    himitsu_height: float
    himitsu_roof: float
    hatch_width: float
    hatch_height: float
    wall_out: float
    out_flue_count: int
    out_flue_width: float
    out_flue_height: float

    # 1st chamber & Kedo
    ch1_width: float
    ch1_length: float
    ch1_floor: float
    ch1_springing: float
    ch1_crown: float
    ch1_door_width: float
    ch1_door_height: float
    ch1_door_offset: float
    ch1_takiguchi_diameter: float
    ch1_takiguchi_height: float
    ch1_takiguchi_offset: float
    ch1_spy_width: float
    ch1_spy_height: float
    ch1_spy_height_up: float
    ch1_spy_offset: float
    wall_between: float
    mid_flue_count: int
    mid_flue_width: float
    mid_flue_height: float
    kedo_width: float
    kedo_length: float
    kedo_step: float
    kedo_floor: float
    kedo_springing: float
    kedo_crown: float
    kedo_door_width: float
    kedo_door_height: float
    kedo_door_offset: float
    kedo_takiguchi_diameter: float
    kedo_takiguchi_height: float
    kedo_takiguchi_offset: float
    kedo_spy_width: float
    kedo_spy_height: float
    kedo_spy_height_up: float
    kedo_spy_offset: float
    door_brick: float
    door_arch: float

    # Stack & Chimney
    wall_exit: float
    exit_flue_count: int
    exit_flue_width: float
    exit_flue_height: float
    stack_length: float
    throat_height: float
    stack_roof: float
    damper_offset: float
    damper_thickness: float
    damper_height: float
    bore_diameter: float
    chimney_wall: float
    chimney_base_width: float
    chimney_base_height: float
    top_above_ch1: float
    chimney_top_z: float

    # Setting
    shelf_length: float
    shelf_width: float
    shelf_thickness: float
    post_size: float
    himichi_width: float

    # Axial datum stations along +y (m)
    y_front: float
    y_dh0: float
    y_dh1: float
    y_him1: float
    y_h1_1: float
    y_ch1_1: float
    y_mid1: float
    y_kedo1: float
    y_kexit1: float
    y_stack1: float
    y_chimney_center: float
    brick_length_total: float

    @classmethod
    def of(cls, kiln: BizenKiln) -> BizenGeometry:
        """Compute and validate all dimensional closures."""
        b = kiln.brick
        dg = kiln.dogi
        hm = kiln.himitsu
        ch = kiln.chambers
        st = kiln.stack
        cm = kiln.chimney
        ov = kiln.overcoat
        sg = kiln.setting

        bl = b.length.metres()
        bw = b.width.metres()
        bt = b.thickness.metres()
        if min(bl, bw, bt) <= 0:
            raise ValueError("brick module dimensions must be positive")

        wall_t = ch.wall_thickness.metres()
        arch_t = ch.arch_thickness.metres()
        floor_t = ch.floor_thickness.metres()
        ov_t = ov.thickness.metres()
        if min(wall_t, arch_t, floor_t) <= 0 or ov_t < 0:
            raise ValueError("wall, arch, and floor thicknesses must be positive")

        d_olen = dg.outer_length.metres()
        d_fw = dg.front_wall.metres()
        d_fwid = dg.front_width.metres()
        d_bwid = dg.back_width.metres()
        d_cr = dg.crown.metres()
        d_fcr = dg.front_crown.metres()
        d_bcr = dg.back_crown.metres()
        d_hl = dg.hearth_length.metres()
        dd_w = dg.door_width.metres()
        dd_h = dg.door_height.metres()
        dd_b = dg.door_brick.metres()
        air_w = dg.air_width.metres()
        air_h = dg.air_height.metres()
        lint = dg.lintel.metres()
        fire_w = dg.fire_width.metres()
        fire_h = dg.fire_height.metres()
        mempo_sz = dg.mempo_size.metres()
        spy_d = dg.spy_diameter.metres()
        tiers = dg.step_tiers.count()

        if d_fw <= 0 or d_fw >= d_olen:
            raise ValueError("dogi front wall must sit inside dogi outer length")
        if d_fwid <= dd_w or d_bwid < d_fwid:
            raise ValueError("dogi width must clear door width and widen toward back")
        if d_cr < max(d_fcr, d_bcr) or min(d_fcr, d_bcr) <= dd_h + 0.05:
            raise ValueError("dogi crown heights must exceed dogi door height")
        if dd_b <= 0 or dd_b > d_fw + 1e-9:
            raise ValueError("dogi door bricking cannot exceed dogi front wall thickness")
        if max(air_w, fire_w) >= dd_w - 0.04:
            raise ValueError("air duct and fire hole must fit inside dogi door width")
        if air_h + lint + fire_h >= dd_h - 0.02:
            raise ValueError("air duct + lintel + fire hole exceed dogi door crown")
        if tiers < 1:
            raise ValueError("dogi step tiers must be at least 1")

        w_in = hm.wall_in.metres()
        n_in = hm.in_flue_count.count()
        fi_w = hm.in_flue_width.metres()
        fi_h = hm.in_flue_height.metres()
        hm_len = hm.length.metres()
        hm_h = hm.height.metres()
        hm_rt = hm.roof_thickness.metres()
        ha_w = hm.hatch_width.metres()
        ha_h = hm.hatch_height.metres()
        w_out = hm.wall_out.metres()
        n_out = hm.out_flue_count.count()
        fo_w = hm.out_flue_width.metres()
        fo_h = hm.out_flue_height.metres()

        if n_in < 1 or n_in * fi_w >= d_bwid - 0.15:
            raise ValueError("himitsu entrance flues leave insufficient pier width")
        if n_out < 1 or n_out * fo_w >= d_bwid - 0.15:
            raise ValueError("himitsu exit flues leave insufficient pier width")
        if hm_len <= 0 or max(fi_h, fo_h) >= hm_h:
            raise ValueError("himitsu height must clear both entrance and exit flues")
        if ha_w > hm_len + 0.04 or ha_h >= hm_h:
            raise ValueError("himitsu side crawl hatch exceeds himitsu envelope")

        c1_w = ch.ch1_width.metres()
        c1_l = ch.ch1_length.metres()
        c1_fl = ch.ch1_floor.metres()
        c1_sp = ch.ch1_springing.metres()
        c1_cr = ch.ch1_crown.metres()
        c1_dw = ch.ch1_door_width.metres()
        c1_dh = ch.ch1_door_height.metres()
        c1_do = ch.ch1_door_offset.metres()
        c1_td = ch.ch1_takiguchi_diameter.metres()
        c1_th = ch.ch1_takiguchi_height.metres()
        c1_to = ch.ch1_takiguchi_offset.metres()
        c1_sw = ch.ch1_spy_width.metres()
        c1_sh = ch.ch1_spy_height.metres()
        c1_sz = ch.ch1_spy_height_up.metres()
        c1_so = ch.ch1_spy_offset.metres()

        w_mid = ch.wall_between.metres()
        n_mid = ch.mid_flue_count.count()
        fm_w = ch.mid_flue_width.metres()
        fm_h = ch.mid_flue_height.metres()

        k_w = ch.kedo_width.metres()
        k_l = ch.kedo_length.metres()
        k_step = ch.kedo_step.metres()
        k_fl = c1_fl + k_step
        k_sp = ch.kedo_springing.metres()
        k_cr = ch.kedo_crown.metres()
        k_dw = ch.kedo_door_width.metres()
        k_dh = ch.kedo_door_height.metres()
        k_do = ch.kedo_door_offset.metres()
        k_td = ch.kedo_takiguchi_diameter.metres()
        k_th = ch.kedo_takiguchi_height.metres()
        k_to = ch.kedo_takiguchi_offset.metres()
        k_sw = ch.kedo_spy_width.metres()
        k_sh = ch.kedo_spy_height.metres()
        k_sz = ch.kedo_spy_height_up.metres()
        k_so = ch.kedo_spy_offset.metres()

        db_t = ch.door_brick.metres()
        da_t = ch.door_arch.metres()

        if d_bcr > c1_fl + hm_h + hm_rt:
            raise ValueError("dogi back crown must not exceed wall-d-h top")
        if c1_w < d_bwid or k_w > c1_w:
            raise ValueError("1st chamber must be at least as wide as dogi and kedo")
        if c1_cr <= c1_sp or k_cr <= k_sp:
            raise ValueError("chamber crown must exceed springing height")
        c1_arch_check = AsymmetricArch(c1_l, c1_sp, c1_cr - c1_sp, 0.5 * c1_l)
        c1_door_cap = min(
            c1_arch_check.inside(c1_do),
            c1_arch_check.inside(c1_do + c1_dw),
        )
        if c1_do < 0.04 or c1_do + c1_dw > c1_l - 0.04 or c1_dh + da_t > c1_door_cap + 0.01:
            raise ValueError("1st chamber doorway exceeds side wall envelope")
        if c1_so - c1_sw / 2 < c1_do + c1_dw + 0.02 or c1_so + c1_sw / 2 > c1_l - 0.02:
            raise ValueError("1st chamber mempo ana conflicts with doorway or rear partition")
        if c1_sz + c1_sh / 2 > c1_sp - 0.02:
            raise ValueError("1st chamber mempo ana exceeds side wall springing height")
        if (
            c1_to - c1_td / 2 < c1_do + 0.01
            or c1_to + c1_td / 2 > c1_do + c1_dw - 0.01
            or c1_th + c1_td / 2 > c1_dh - c1_dw / 2
        ):
            raise ValueError("1st chamber takiguchi must sit inside door bricking")
        if n_mid < 1 or n_mid * fm_w >= k_w - 0.15:
            raise ValueError("partition 1-kedo flues leave insufficient pier width")
        if k_do < 0.04 or k_do + k_dw > k_l - 0.04 or k_dh + da_t >= k_sp + 0.02:
            raise ValueError("kedo doorway exceeds side wall envelope")
        if k_so - k_sw / 2 < k_do + k_dw + 0.02 or k_so + k_sw / 2 > k_l - 0.02:
            raise ValueError("kedo spy hole conflicts with doorway or exit wall")
        if k_sz + k_sh / 2 > k_sp - 0.02:
            raise ValueError("kedo spy hole exceeds side wall springing height")

        w_ex = st.wall_exit.metres()
        n_ex = st.exit_flue_count.count()
        fe_w = st.exit_flue_width.metres()
        fe_h = st.exit_flue_height.metres()
        st_l = st.length.metres()
        st_th = st.throat_height.metres()
        st_rt = st.roof_thickness.metres()
        dm_off = st.damper_offset.metres()
        dm_t = st.damper_thickness.metres()
        dm_h = st.damper_height.metres()

        if n_ex < 1 or n_ex * fe_w >= k_w - 0.15:
            raise ValueError("kedo exit flues leave insufficient pier width")
        if dm_off <= dm_t or dm_off >= st_l - dm_t or st_l <= 0.1:
            raise ValueError("damper slot must sit inside converging stack length")
        if dm_h < st_th + st_rt + ov_t:
            raise ValueError("damper plate must span above converging stack roof")

        c_bore = cm.bore_diameter.metres()
        c_wall = cm.wall_thickness.metres()
        c_bw = cm.base_width.metres()
        c_bh = cm.base_height.metres()
        top_above = cm.top_above_ch1.metres()
        c_top = c1_fl + top_above
        if c_bw < c_bore + 2 * c_wall:
            raise ValueError("chimney base width must clear bore + double wall thickness")
        if c_top <= k_fl + c_bh + 0.5:
            raise ValueError("chimney top must rise above its base block")

        sh_l = sg.shelf_length.metres()
        sh_w = sg.shelf_width.metres()
        sh_t = sg.shelf_thickness.metres()
        p_sz = sg.post_size.metres()
        hmc_w = sg.himichi_width.metres()
        if hmc_w <= 0 or hmc_w + sh_w >= c1_l - 0.05:
            raise ValueError("himichi trough width leaves insufficient room for ch1 shelves")

        y_dh0 = d_olen
        y_dh1 = y_dh0 + w_in
        y_him1 = y_dh1 + hm_len
        y_h1_1 = y_him1 + w_out
        y_ch1_1 = y_h1_1 + c1_l
        y_mid1 = y_ch1_1 + w_mid
        y_kedo1 = y_mid1 + k_l
        y_kexit1 = y_kedo1 + w_ex
        y_stack1 = y_kexit1 + st_l
        y_chimney_center = y_stack1 + c_bw / 2
        total_len = y_stack1 + c_bw

        return cls(
            brick_length=bl,
            brick_width=bw,
            brick_thickness=bt,
            wall_thickness=wall_t,
            arch_thickness=arch_t,
            floor_thickness=floor_t,
            overcoat=ov_t,
            dogi_outer_length=d_olen,
            dogi_front_wall=d_fw,
            dogi_front_width=d_fwid,
            dogi_back_width=d_bwid,
            dogi_crown=d_cr,
            dogi_front_crown=d_fcr,
            dogi_back_crown=d_bcr,
            dogi_hearth_length=d_hl,
            dogi_door_width=dd_w,
            dogi_door_height=dd_h,
            dogi_door_brick=dd_b,
            air_width=air_w,
            air_height=air_h,
            lintel=lint,
            fire_width=fire_w,
            fire_height=fire_h,
            mempo_size=mempo_sz,
            spy_diameter=spy_d,
            step_tiers=tiers,
            wall_in=w_in,
            in_flue_count=n_in,
            in_flue_width=fi_w,
            in_flue_height=fi_h,
            himitsu_length=hm_len,
            himitsu_height=hm_h,
            himitsu_roof=hm_rt,
            hatch_width=ha_w,
            hatch_height=ha_h,
            wall_out=w_out,
            out_flue_count=n_out,
            out_flue_width=fo_w,
            out_flue_height=fo_h,
            ch1_width=c1_w,
            ch1_length=c1_l,
            ch1_floor=c1_fl,
            ch1_springing=c1_sp,
            ch1_crown=c1_cr,
            ch1_door_width=c1_dw,
            ch1_door_height=c1_dh,
            ch1_door_offset=c1_do,
            ch1_takiguchi_diameter=c1_td,
            ch1_takiguchi_height=c1_th,
            ch1_takiguchi_offset=c1_to,
            ch1_spy_width=c1_sw,
            ch1_spy_height=c1_sh,
            ch1_spy_height_up=c1_sz,
            ch1_spy_offset=c1_so,
            wall_between=w_mid,
            mid_flue_count=n_mid,
            mid_flue_width=fm_w,
            mid_flue_height=fm_h,
            kedo_width=k_w,
            kedo_length=k_l,
            kedo_step=k_step,
            kedo_floor=k_fl,
            kedo_springing=k_sp,
            kedo_crown=k_cr,
            kedo_door_width=k_dw,
            kedo_door_height=k_dh,
            kedo_door_offset=k_do,
            kedo_takiguchi_diameter=k_td,
            kedo_takiguchi_height=k_th,
            kedo_takiguchi_offset=k_to,
            kedo_spy_width=k_sw,
            kedo_spy_height=k_sh,
            kedo_spy_height_up=k_sz,
            kedo_spy_offset=k_so,
            door_brick=db_t,
            door_arch=da_t,
            wall_exit=w_ex,
            exit_flue_count=n_ex,
            exit_flue_width=fe_w,
            exit_flue_height=fe_h,
            stack_length=st_l,
            throat_height=st_th,
            stack_roof=st_rt,
            damper_offset=dm_off,
            damper_thickness=dm_t,
            damper_height=dm_h,
            bore_diameter=c_bore,
            chimney_wall=c_wall,
            chimney_base_width=c_bw,
            chimney_base_height=c_bh,
            top_above_ch1=top_above,
            chimney_top_z=c_top,
            shelf_length=sh_l,
            shelf_width=sh_w,
            shelf_thickness=sh_t,
            post_size=p_sz,
            himichi_width=hmc_w,
            y_front=d_fw,
            y_dh0=y_dh0,
            y_dh1=y_dh1,
            y_him1=y_him1,
            y_h1_1=y_h1_1,
            y_ch1_1=y_ch1_1,
            y_mid1=y_mid1,
            y_kedo1=y_kedo1,
            y_kexit1=y_kexit1,
            y_stack1=y_stack1,
            y_chimney_center=y_chimney_center,
            brick_length_total=total_len,
        )

    def dogi_half_width(self, y: float) -> float:
        """Inside half-width of the boat-nosed dogi along ``y`` (m)."""
        t = min(max(y / self.dogi_outer_length, 0.0), 1.0)
        hw0 = self.dogi_front_width / 2
        hw1 = self.dogi_back_width / 2
        return hw0 + (hw1 - hw0) * (1.0 - (1.0 - t) ** 2)

    def dogi_crown_z(self, y: float) -> float:
        """Inside centerline crown height of the dogi arch along ``y`` above z=0 (m)."""
        t = min(max((y - self.y_front) / (self.y_dh0 - self.y_front), 0.0), 1.0)
        t_peak = 0.55
        if t <= t_peak:
            u = 1.0 - t / t_peak
            return self.dogi_crown - (self.dogi_crown - self.dogi_front_crown) * (u**2)
        u = (t - t_peak) / (1.0 - t_peak)
        return self.dogi_crown - (self.dogi_crown - self.dogi_back_crown) * (u**2)

    def dogi_floor_z(self, y: float) -> float:
        """Sloped earth/brick dogi floor elevation above front datum ``z=0`` (m)."""
        if y <= self.dogi_hearth_length:
            return 0.0
        if y >= self.y_dh0:
            return self.ch1_floor
        frac = (y - self.dogi_hearth_length) / (self.y_dh0 - self.dogi_hearth_length)
        return self.ch1_floor * frac

    def stack_half_width(self, y: float) -> float:
        """Inside half-width of the converging collector stack along ``y`` (m)."""
        t = min(max((y - self.y_kexit1) / self.stack_length, 0.0), 1.0)
        hw0 = self.kedo_width / 2
        hw1 = self.bore_diameter / 2
        return hw1 + (hw0 - hw1) * ((1.0 - t) ** 1.35)

    @property
    def ch1_arch(self) -> AsymmetricArch:
        return AsymmetricArch(
            self.ch1_length,
            self.ch1_floor + self.ch1_springing,
            self.ch1_crown - self.ch1_springing,
            0.5 * self.ch1_length,
        )

    @property
    def kedo_arch(self) -> AsymmetricArch:
        return AsymmetricArch(
            self.kedo_length,
            self.kedo_floor + self.kedo_springing,
            self.kedo_crown - self.kedo_springing,
            0.5 * self.kedo_length,
        )

    @property
    def outer_width(self) -> float:
        return self.ch1_width + 2 * self.wall_thickness

    @property
    def overall_width(self) -> float:
        return self.outer_width + 2 * self.overcoat

    @property
    def overall_length(self) -> float:
        return self.brick_length_total + self.overcoat

    @property
    def himitsu_in_area(self) -> float:
        return self.in_flue_count * self.in_flue_width * self.in_flue_height

    @property
    def himitsu_out_area(self) -> float:
        return self.out_flue_count * self.out_flue_width * self.out_flue_height

    @property
    def ch1_exit_area(self) -> float:
        return self.mid_flue_count * self.mid_flue_width * self.mid_flue_height

    @property
    def kedo_exit_area(self) -> float:
        return self.exit_flue_count * self.exit_flue_width * self.exit_flue_height

    @property
    def chimney_bore_area(self) -> float:
        return math.pi * (self.bore_diameter / 2) ** 2

    @property
    def dogi_volume(self) -> float:
        # Mean cross-section integrated across the 80..86 in dogi
        n = 12
        dy = (self.y_dh0 - self.y_front) / n
        total = 0.0
        for i in range(n):
            ym = self.y_front + (i + 0.5) * dy
            area = math.pi * self.dogi_half_width(ym) * self.dogi_crown_z(ym) / 2.0
            floor_area = 2.0 * self.dogi_half_width(ym) * self.dogi_floor_z(ym) * 0.45
            total += max(0.2, area - floor_area) * dy
        return total

    @property
    def himitsu_volume(self) -> float:
        return self.dogi_back_width * self.himitsu_length * self.himitsu_height

    @property
    def ch1_volume(self) -> float:
        sec = self.ch1_length * self.ch1_springing + self.ch1_arch.segment_area
        return sec * self.ch1_width

    @property
    def kedo_volume(self) -> float:
        sec = self.kedo_length * self.kedo_springing + self.kedo_arch.segment_area
        return sec * self.kedo_width

    @property
    def total_volume(self) -> float:
        return self.dogi_volume + self.himitsu_volume + self.ch1_volume + self.kedo_volume


def _flue_x_centers(span_w: float, count: int, flue_w: float) -> tuple[float, ...]:
    """Symmetric flue x-centers distributed cleanly across ``[-span_w/2, +span_w/2]``."""
    step = span_w / (count + 1)
    half = span_w / 2
    out: list[float] = []
    for k in range(count):
        xc = -half + (k + 1) * step
        # Clamp strictly inside inside-span with half flue width clearance
        out.append(max(-half + flue_w * 0.65, min(half - flue_w * 0.65, xc)))
    return tuple(out)


def _wall_courses(
    prefix: str,
    mat: str,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    shape: laid.Shape,
    cutters: tuple[bd.Part, ...] = (),
) -> list[KilnPart]:
    """Lay running-bond brick courses across ``x0..x1`` (depth ``y1-y0``, height ``z1-z0``)."""
    n_c = max(1, round((z1 - z0) / shape.thickness))
    step_z = (z1 - z0) / n_c
    bricks: list[laid.Brick] = []
    for c in range(n_c):
        zb = z0 + c * step_z
        zt = z0 + (c + 1) * step_z
        stag = 0.0 if c % 2 == 0 else shape.length * 0.45
        pos = x0 - stag
        k_idx = 0
        while pos < x1 - 1e-6:
            xa = max(x0, pos)
            xb = min(x1, pos + shape.length)
            if xb - xa > 0.01:
                k_idx += 1
                bricks.append(
                    laid.Brick(
                        f"{prefix} c{c + 1}.{k_idx}",
                        c + 1,
                        mat,
                        laid.Shape(shape.name, xb - xa, y1 - y0, zt - zb),
                        (xa, y0, zb),
                        (xb, y1, zt),
                    )
                )
            pos += shape.length
    return _laid_parts(bricks, WALL_KIND, cutters)


def _pier_wall(
    name: str,
    mat: str,
    y0: float,
    y1: float,
    half_in: float,
    half_out: float,
    z_floor: float,
    flue_h: float,
    flue_w: float,
    flue_centers: tuple[float, ...],
    z_top: float,
    shape: laid.Shape,
    z_top_back: float | None = None,
) -> list[KilnPart]:
    """Build a partition cross-wall pierced by bottom flues and solid upper brickwork."""
    parts: list[KilnPart] = []
    flue_top = z_floor + flue_h
    edges = [-half_out]
    for xc in flue_centers:
        edges.append(xc - flue_w / 2)
        edges.append(xc + flue_w / 2)
    edges.append(half_out)
    # Build piers (even intervals in edges) from z_floor to flue_top
    for i in range(0, len(edges), 2):
        xa, xb = edges[i], edges[i + 1]
        if xb - xa > 0.01:
            parts.extend(
                _wall_courses(
                    f"{name} pier {i // 2 + 1}",
                    mat,
                    xa,
                    xb,
                    y0,
                    y1,
                    z_floor,
                    flue_top,
                    shape,
                )
            )
    # Upper brickwork bridging all flues from flue_top to z_top (and optional z_top_back)
    _ = half_in
    if z_top_back is None:
        parts.extend(
            _wall_courses(f"{name} upper", mat, -half_out, half_out, y0, y1, flue_top, z_top, shape)
        )
    else:
        ym = 0.5 * (y0 + y1)
        parts.extend(
            _wall_courses(
                f"{name} upper F", mat, -half_out, half_out, y0, ym, flue_top, z_top, shape
            )
        )
        parts.extend(
            _wall_courses(
                f"{name} upper B", mat, -half_out, half_out, ym, y1, flue_top, z_top_back, shape
            )
        )
    return parts


def _side_wall_y(
    prefix: str,
    mat: str,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    shape: laid.Shape,
    cutters: tuple[bd.Part, ...] = (),
    arch_trim: tuple[float, bd.Part] | None = None,
) -> list[KilnPart]:
    """Build a chamber side wall in running-bond courses along ``y0..y1`` with port cutouts."""
    n_c = max(1, round((z1 - z0) / shape.thickness))
    step_z = (z1 - z0) / n_c
    bricks: list[laid.Brick] = []
    for c in range(n_c):
        zb = z0 + c * step_z
        zt = z0 + (c + 1) * step_z
        stag = 0.0 if c % 2 == 0 else shape.length * 0.45
        pos = y0 - stag
        k_idx = 0
        while pos < y1 - 1e-6:
            ya = max(y0, pos)
            yb = min(y1, pos + shape.length)
            if yb - ya > 0.01:
                k_idx += 1
                bricks.append(
                    laid.Brick(
                        f"{prefix} c{c + 1}.{k_idx}",
                        c + 1,
                        mat,
                        laid.Shape(shape.name, x1 - x0, yb - ya, zt - zb),
                        (x0, ya, zb),
                        (x1, yb, zt),
                    )
                )
            pos += shape.length
    if arch_trim is None:
        return _laid_parts(bricks, WALL_KIND, cutters)
    z_spr, envelope = arch_trim
    out: list[KilnPart] = []
    for p in laid.parts(bricks):
        cands = (
            _common_parts(p.solid, envelope)
            if z_spr + 1e-6 < p.solid.bounding_box().max.Z / MM
            else [p.solid]
        )
        pieces_out = [
            sol for cand in cands for sol in (_cut_solid(cand, cutters) if cutters else (cand,))
        ]
        if len(pieces_out) == 1:
            out.append(KilnPart(p.name, WALL_KIND, p.material, pieces_out[0]))
        else:
            for idx, sol in enumerate(pieces_out, start=1):
                out.append(KilnPart(f"{p.name}#{idx}", WALL_KIND, p.material, sol))
    return out


def _chamber_n_arc(arch: AsymmetricArch, brick_t: float) -> int:
    """Course count around a chamber vault arch ring."""
    arc_len = 0.5 * math.pi * math.hypot(arch.span / 2, arch.rise)
    return max(8, round(arc_len / brick_t))


def _arch_curve_pts(
    arch: AsymmetricArch, y0: float, n_arc: int, offset: float, steps: int = 6
) -> list[tuple[float, float]]:
    """Sample polygonized arch points along ``(y, z)`` matching vault brick segmentation."""
    thetas = [math.pi * (m + s / steps) / n_arc for m in range(n_arc) for s in range(steps)]
    thetas.append(math.pi)
    return [(y0 + u, z) for u, z, _ in (arch.point_and_normal(th, offset) for th in thetas)]


def _dogi_ring_loft(
    g: BizenGeometry,
    y0: float,
    y1: float,
    th0: float,
    th1: float,
    off0: float,
    off1: float,
    steps: int = 4,
) -> bd.Part:
    """Ruled loft of one tapered dogi vault or overcoat tile cleanly connecting ``y0`` to ``y1``."""
    faces: list[bd.Face] = []
    for y in (y0, y1):
        hw = g.dogi_half_width(y)
        cz = g.dogi_crown_z(y)
        arch_y = AsymmetricArch(2 * hw, 0.0, cz, hw)
        pts = [(u - hw, max(0.0, z)) for u, z in arch_y.ring_points(th0, th1, off0, off1, steps)]
        face_2d = bd.make_face(bd.Polyline(*[(x * MM, z * MM) for x, z in pts], close=True))
        plane = bd.Plane(origin=(0.0, y * MM, 0.0), x_dir=(1, 0, 0), z_dir=(0, -1, 0))
        faces.extend((plane * face_2d).faces())
    lofted = bd.loft(faces, ruled=True)
    assert isinstance(lofted, bd.Part)
    return lofted


def _chamber_vault(
    name: str,
    mat: str,
    arch: AsymmetricArch,
    y0: float,
    x_in_half: float,
    arch_t: float,
    wall_t: float,
    brick_l: float,
    brick_t: float,
    cutters: tuple[bd.Part, ...] = (),
    y_clip: tuple[float, float] | None = None,
) -> list[KilnPart]:
    """Vault bricks sweeping along ``y`` across ``x_in_half + wall_t`` on both sides."""
    span_x = x_in_half + wall_t
    n_arc = _chamber_n_arc(arch, brick_t)
    n_runs = max(3, round((2 * span_x) / brick_l))
    if n_runs % 2 == 0:
        n_runs += 1
    clip_box = (
        box(
            (-span_x - 0.1, y_clip[0], arch.springing - 0.02),
            (span_x + 0.1, y_clip[1], arch.springing + arch.rise + arch_t + 0.1),
        )
        if y_clip is not None
        else None
    )
    parts: list[KilnPart] = []
    for m in range(n_arc):
        th0 = math.pi * m / n_arc
        th1 = math.pi * (m + 1) / n_arc
        pts = arch.ring_points(th0, th1, 0.0, arch_t, steps=6)
        ring_pts = [(y0 + u, z) for u, z in pts]
        xs = [-span_x + (2 * span_x) * j / n_runs for j in range(n_runs + 1)]
        for j in range(n_runs):
            sol = along_profile(ring_pts, xs[j], xs[j + 1])
            clipped = _common_parts(sol, clip_box) if clip_box is not None else [sol]
            for piece_raw in clipped:
                if piece_raw.volume / MM**3 <= MIN_PIECE_M3:
                    continue
                if cutters and xs[j + 1] > x_in_half - 0.02:
                    for idx, piece_sol in enumerate(_cut_solid(piece_raw, cutters), start=1):
                        suffix = "" if idx == 1 else f"#{idx}"
                        parts.append(
                            KilnPart(f"{name} v{m + 1}.{j + 1}{suffix}", ARCH_KIND, mat, piece_sol)
                        )
                else:
                    parts.append(KilnPart(f"{name} v{m + 1}.{j + 1}", ARCH_KIND, mat, piece_raw))
    return parts


def _door_assembly(
    name: str,
    door_mat: str,
    arch_mat: str,
    x_in: float,
    wall_t: float,
    overcoat_t: float,
    door_brick: float,
    door_arch: float,
    y_door0: float,
    door_w: float,
    door_h: float,
    z_floor: float,
    shape: laid.Shape,
    takiguchi_y: float,
    takiguchi_z: float,
    takiguchi_d: float,
    has_door_brick: bool = True,
) -> tuple[bd.Part, list[KilnPart]]:
    """Build arched right-side door cutter, masonry arch ring, door bricking & takiguchi plug."""
    yc = y_door0 + door_w / 2
    r_in = door_w / 2
    z_spr = z_floor + door_h - r_in
    eps = 0.04
    span_x = wall_t + overcoat_t + 2 * eps
    n_v = 7
    r_out = r_in + door_arch
    inner_pts = (
        [(yc - r_in, z_floor)]
        + [
            (yc - r_in * math.cos(math.pi * k / n_v), z_spr + r_in * math.sin(math.pi * k / n_v))
            for k in range(n_v + 1)
        ]
        + [(yc + r_in, z_floor)]
    )
    inner_face = bd.make_face(
        bd.Polyline(*[(yy * MM, zz * MM) for yy, zz in inner_pts], close=True)
    )
    inner_raw = bd.extrude(inner_face, amount=span_x * MM)
    assert isinstance(inner_raw, bd.Part)
    inner_hole = bd.Plane.YZ.offset((x_in - eps) * MM).location * inner_raw
    assert isinstance(inner_hole, bd.Part)

    outer_pts = (
        [(yc - r_in, z_floor), (yc - r_in, z_spr)]
        + [
            (yc - r_out * math.cos(math.pi * k / n_v), z_spr + r_out * math.sin(math.pi * k / n_v))
            for k in range(n_v + 1)
        ]
        + [(yc + r_in, z_spr), (yc + r_in, z_floor)]
    )
    outer_face = bd.make_face(
        bd.Polyline(*[(yy * MM, zz * MM) for yy, zz in outer_pts], close=True)
    )
    outer_raw = bd.extrude(outer_face, amount=span_x * MM)
    assert isinstance(outer_raw, bd.Part)
    cutter = bd.Plane.YZ.offset((x_in - eps) * MM).location * outer_raw
    assert isinstance(cutter, bd.Part)

    parts: list[KilnPart] = []

    for k in range(n_v):
        t0 = math.pi * k / n_v
        t1 = math.pi * (k + 1) / n_v
        u0, z0 = yc - r_in * math.cos(t0), z_spr + r_in * math.sin(t0)
        u1, z1 = yc - r_in * math.cos(t1), z_spr + r_in * math.sin(t1)
        u2, z2 = yc - r_out * math.cos(t1), z_spr + r_out * math.sin(t1)
        u3, z3 = yc - r_out * math.cos(t0), z_spr + r_out * math.sin(t0)
        yz_pts = [(u0, z0), (u1, z1), (u2, z2), (u3, z3)]
        face = bd.make_face(bd.Polyline(*[(yy * MM, zz * MM) for yy, zz in yz_pts], close=True))
        v_raw = bd.extrude(face, amount=wall_t * MM)
        assert isinstance(v_raw, bd.Part)
        v_part = bd.Plane.YZ.offset(x_in * MM).location * v_raw
        assert isinstance(v_part, bd.Part)
        parts.append(KilnPart(f"{name} arch.{k + 1}", ARCH_KIND, arch_mat, v_part))

    if has_door_brick:
        x_db0 = x_in + (wall_t - door_brick)
        x_db1 = x_in + wall_t
        tak_bore = cylinder_at(
            (x_in - eps, takiguchi_y, takiguchi_z),
            (1.0, 0.0, 0.0),
            takiguchi_d / 2,
            wall_t + 2 * eps,
        )
        # Trimmed horizontal courses filling doorway arch outline minus takiguchi
        n_c = max(1, round(door_h / shape.thickness))
        dz = door_h / n_c
        for c in range(n_c):
            zb = z_floor + c * dz
            zt = z_floor + (c + 1) * dz
            row_raw = box((x_db0, y_door0, zb), (x_db1, y_door0 + door_w, zt))
            for trimmed in _common_parts(row_raw, inner_hole):
                for piece_s in _cut_solid(trimmed, tak_bore):
                    parts.append(KilnPart(f"{name} brick c{c + 1}", DOOR_KIND, door_mat, piece_s))
        # Takiguchi plug flush inside door bricking
        plug = cylinder_at(
            (x_db0, takiguchi_y, takiguchi_z),
            (1.0, 0.0, 0.0),
            takiguchi_d / 2,
            door_brick,
        )
        parts.append(KilnPart(f"{name} takiguchi plug", PLUG_KIND, door_mat, plug))

    return cutter, parts


def _dogi_parts(g: BizenGeometry, kiln: BizenKiln) -> tuple[list[KilnPart], list[bd.Part]]:
    """Boat-nosed front wall, arched door+air/fire bricking, tapered vault rings & dogi shelves."""
    mat = kiln.dogi.material.text()
    door_mat = kiln.chambers.door_material.text()
    parts: list[KilnPart] = []

    # 1. Cutters for right-side mempo (2 squares) and lower spy holes (2 circles)
    mempo_boxes: list[bd.Part] = []
    spy_bores: list[bd.Part] = []
    y_mempos = (g.y_front + 0.45 * (g.y_dh0 - g.y_front), g.y_front + 0.78 * (g.y_dh0 - g.y_front))
    z_mempos = (0.42 * g.dogi_crown, 0.30 * g.dogi_crown)
    for ym, zm in zip(y_mempos, z_mempos, strict=True):
        hw = g.dogi_half_width(ym)
        cz = g.dogi_crown_z(ym)
        half_m = g.mempo_size / 2
        x_in_m = hw * math.sqrt(max(0.05, 1.0 - min((zm + half_m) / cz, 0.95) ** 2))
        mempo_boxes.append(
            box(
                (x_in_m - 0.06, ym - half_m, zm - half_m),
                (hw + g.arch_thickness + g.overcoat + 0.08, ym + half_m, zm + half_m),
            )
        )
    y_spies = (g.y_front + 0.56 * (g.y_dh0 - g.y_front), g.y_front + 0.86 * (g.y_dh0 - g.y_front))
    z_spies = (0.28, 0.45)
    for ys, zs in zip(y_spies, z_spies, strict=True):
        hw = g.dogi_half_width(ys)
        cz = g.dogi_crown_z(ys)
        x_in_s = hw * math.sqrt(max(0.05, 1.0 - min((zs + g.spy_diameter / 2) / cz, 0.95) ** 2))
        spy_bores.append(
            cylinder_at(
                (x_in_s - 0.06, ys, zs),
                (1.0, 0.0, 0.0),
                g.spy_diameter / 2,
                hw - x_in_s + g.arch_thickness + g.overcoat + 0.14,
            )
        )
    dogi_side_cutters = tuple(mempo_boxes + spy_bores)

    # 2. Front dogi wall (y = 0 .. y_front) + arched door + air duct + lintel + fire hole
    hw_f = g.dogi_half_width(g.y_front)
    cz_f = g.dogi_front_crown
    r_door = g.dogi_door_width / 2
    h_arch_d = g.dogi_door_height
    door_arch = AsymmetricArch(g.dogi_door_width, 0.0, h_arch_d, r_door)
    arch_f = AsymmetricArch(2 * hw_f, 0.0, cz_f, hw_f)
    front_thetas = [math.pi * (k + s / 4) / 13 for k in range(13) for s in range(4)] + [math.pi]
    front_pts = [
        (u - hw_f, max(0.0, z))
        for u, z, _ in (arch_f.point_and_normal(th, g.arch_thickness) for th in front_thetas)
    ]
    front_shell = profile(front_pts, 0.0, g.y_front)
    door_hole_poly = [
        (-r_door + i * g.dogi_door_width / 12, door_arch.inside(i * g.dogi_door_width / 12))
        for i in range(13)
    ]
    dogi_door_cutter = profile(door_hole_poly, -0.02, g.y_front + 0.02)

    n_cf = max(4, round((cz_f + g.arch_thickness) / g.brick_thickness))
    dz_f = (cz_f + g.arch_thickness) / n_cf
    for c in range(n_cf):
        zb = c * dz_f
        zt = (c + 1) * dz_f
        raw = box((-hw_f - g.wall_thickness, 0.0, zb), (hw_f + g.wall_thickness, g.y_front, zt))
        piece_i = 0
        for trimmed in _common_parts(raw, front_shell):
            for s in _cut_solid(trimmed, dogi_door_cutter):
                piece_i += 1
                parts.append(KilnPart(f"dogi front c{c + 1}.{piece_i}", FIREBOX_KIND, mat, s))

    # Bricked closure inside dogi door with bottom AIR DUCT, 4 in lintel, and FIRE HOLE
    z_fire0 = g.air_height + g.lintel
    db_y0 = g.y_front - g.dogi_door_brick
    port_cuts_shifted = (
        box(
            (-g.air_width / 2, db_y0 - 0.02, 0.0),
            (g.air_width / 2, g.y_front + 0.02, g.air_height),
        ),
        box(
            (-g.fire_width / 2, db_y0 - 0.02, z_fire0),
            (g.fire_width / 2, g.y_front + 0.02, z_fire0 + g.fire_height),
        ),
    )
    n_cd = max(2, round(h_arch_d / g.brick_thickness))
    dz_d = h_arch_d / n_cd
    for c in range(n_cd):
        zb = c * dz_d
        zt = (c + 1) * dz_d
        raw = box((-r_door, db_y0, zb), (r_door, g.y_front, zt))
        piece_i = 0
        for trimmed in _common_parts(raw, dogi_door_cutter):
            for s in _cut_solid(trimmed, port_cuts_shifted):
                piece_i += 1
                parts.append(KilnPart(f"dogi door c{c + 1}.{piece_i}", DOOR_KIND, door_mat, s))

    # 3. Tapered dogi vault rings lofted smoothly from y_front .. y_dh0
    n_rings = 8
    dy = (g.y_dh0 - g.y_front) / n_rings

    for r_idx in range(n_rings):
        y0 = g.y_front + r_idx * dy
        y1 = g.y_front + (r_idx + 1) * dy
        n_v = 13
        for k in range(n_v):
            th0 = math.pi * k / n_v
            th1 = math.pi * (k + 1) / n_v
            sol = _dogi_ring_loft(g, y0, y1, th0, th1, 0.0, g.arch_thickness, steps=4)
            pieces_out = _cut_solid(sol, dogi_side_cutters)
            for p_i, piece_sol in enumerate(pieces_out, start=1):
                parts.append(
                    KilnPart(
                        f"dogi ring {r_idx + 1}.{k + 1}.{p_i}",
                        FIREBOX_KIND,
                        mat,
                        piece_sol,
                    )
                )

    # 4. Dogi floor paving (level front hearth inside narrowest overlapping ring + brick steps)
    y_h0, y_h1 = g.y_front, g.dogi_hearth_length
    n_h = 3
    for h_i in range(n_h):
        ha = y_h0 + (y_h1 - y_h0) * h_i / n_h
        hb = y_h0 + (y_h1 - y_h0) * (h_i + 1) / n_h
        hw_h_min = g.dogi_half_width(max(g.y_front, ha - 0.5 * dy))
        cz_h_min = min(
            g.dogi_crown_z(max(g.y_front, ha - 0.5 * dy)),
            g.dogi_crown_z(min(g.y_dh0, hb + 0.5 * dy)),
        )
        hw_h = max(
            0.15,
            hw_h_min * math.sqrt(max(0.05, 1.0 - min(g.floor_thickness / cz_h_min, 0.96) ** 2))
            - 0.02,
        )
        parts.append(
            KilnPart(
                f"dogi front hearth floor {h_i + 1}",
                FLOOR_KIND,
                mat,
                box((-hw_h, ha, 0.0), (hw_h, hb, g.floor_thickness)),
            )
        )
    n_steps = g.step_tiers
    y_inc0 = g.dogi_hearth_length
    step_dy = (g.y_dh0 - y_inc0) / n_steps
    prev_z = g.floor_thickness
    for s_idx in range(n_steps):
        ys0 = y_inc0 + s_idx * step_dy
        ys1 = y_inc0 + (s_idx + 1) * step_dy
        yc_s = 0.5 * (ys0 + ys1)
        hw_min = g.dogi_half_width(max(g.y_front, ys0 - 0.5 * dy))
        cz_min = min(
            g.dogi_crown_z(max(g.y_front, ys0 - 0.5 * dy)),
            g.dogi_crown_z(min(g.y_dh0, ys1 + 0.5 * dy)),
        )
        zf_next = g.dogi_floor_z(ys1)
        zf_bot = max(0.0, zf_next - g.floor_thickness)
        hw_earth = max(
            0.15, hw_min * math.sqrt(max(0.05, 1.0 - min(zf_next / cz_min, 0.96) ** 2)) - 0.03
        )
        # Brick step riser connecting previous step/hearth up to this floor tread
        has_riser = zf_bot > prev_z + 1e-4
        if has_riser:
            parts.append(
                KilnPart(
                    f"dogi step riser {s_idx + 1}",
                    FLOOR_KIND,
                    mat,
                    box((-hw_earth, ys0, prev_z), (hw_earth, ys0 + g.floor_thickness, zf_bot)),
                )
            )
            parts.append(
                KilnPart(
                    f"dogi riser earth {s_idx + 1}",
                    HILL_KIND,
                    FILL_MAT,
                    box((-hw_earth, ys0, 0.0), (hw_earth, ys0 + g.floor_thickness, prev_z)),
                )
            )
        ys_earth = ys0 + g.floor_thickness if has_riser else ys0
        if zf_bot > 1e-4 and ys1 > ys_earth + 1e-4:
            parts.append(
                KilnPart(
                    f"dogi incline earth {s_idx + 1}",
                    HILL_KIND,
                    FILL_MAT,
                    box((-hw_earth, ys_earth, 0.0), (hw_earth, ys1, zf_bot)),
                )
            )
        parts.append(
            KilnPart(
                f"dogi step floor {s_idx + 1}",
                FLOOR_KIND,
                mat,
                box((-hw_earth, ys0, zf_bot), (hw_earth, ys1, zf_next)),
            )
        )
        prev_z = zf_next
        # Step shelf platform supported by posts on dogi floor/earth step (Fig. 4-56)
        z_tier = zf_next
        post_h = max(0.15, (cz_min - z_tier) * 0.30)
        z_sh_top = z_tier + post_h + g.shelf_thickness
        hw_top = hw_min * math.sqrt(max(0.05, 1.0 - min(z_sh_top / cz_min, 0.96) ** 2)) - 0.04
        n_posts = 4
        span_x = max(
            0.12,
            min(hw_earth - g.post_size / 2 - 0.02, hw_top - g.post_size / 2, g.shelf_length * 1.1),
        )
        for p_k in range(n_posts):
            px = -span_x + (2 * span_x) * p_k / (n_posts - 1)
            parts.append(
                KilnPart(
                    f"dogi post {s_idx + 1}.{p_k + 1}",
                    POST_KIND,
                    kiln.setting.post_material.text(),
                    box(
                        (px - g.post_size / 2, yc_s - g.post_size / 2, z_tier),
                        (px + g.post_size / 2, yc_s + g.post_size / 2, z_tier + post_h),
                    ),
                )
            )
        parts.append(
            KilnPart(
                f"dogi step shelf {s_idx + 1}",
                SHELF_KIND,
                kiln.setting.shelf_material.text(),
                box(
                    (-span_x - g.post_size / 2, ys0 + 0.04, z_tier + post_h),
                    (span_x + g.post_size / 2, ys1 - 0.04, z_sh_top),
                ),
            )
        )

    # 5. Return dogi parts and port cutters for overcoat subtraction
    return parts, [dogi_door_cutter, *dogi_side_cutters]


def _himitsu_and_chambers(
    g: BizenGeometry, kiln: BizenKiln
) -> tuple[list[KilnPart], list[bd.Part]]:
    """Build walls, himitsu chamber, 1st chamber + himichi, kedo, and right-side openings."""
    mat = kiln.chambers.material.text()
    door_mat = kiln.chambers.door_material.text()
    shape = laid.Shape("bizen-brick", g.brick_length, g.brick_width, g.brick_thickness)
    parts: list[KilnPart] = []
    cutters: list[bd.Part] = []

    hw_hm = g.dogi_back_width / 2
    hw_hm_out = hw_hm + g.wall_thickness
    hw_1 = g.ch1_width / 2
    hw_1_out = hw_1 + g.wall_thickness
    hw_k = g.kedo_width / 2
    hw_k_out = hw_k + g.wall_thickness

    # 1. Wall between dogi & himitsu (y_dh0 .. y_dh1), 8 x 3x6 in flues at z_ch1_floor
    in_centers = _flue_x_centers(g.dogi_back_width, g.in_flue_count, g.in_flue_width)
    dh_top = g.ch1_floor + g.himitsu_height + g.himitsu_roof
    parts.extend(
        _pier_wall(
            "wall-d-h",
            kiln.himitsu.material.text(),
            g.y_dh0,
            g.y_dh1,
            hw_hm,
            hw_hm_out,
            g.ch1_floor,
            g.in_flue_height,
            g.in_flue_width,
            in_centers,
            dh_top,
            shape,
        )
    )

    # 2. Himitsu chamber (y_dh1 .. y_him1): floor, side walls (right has bricked crawl hatch), cap
    z_hm_top = g.ch1_floor + g.himitsu_height
    parts.append(
        KilnPart(
            "himitsu floor",
            FLOOR_KIND,
            mat,
            box(
                (-hw_hm_out, g.y_dh0, g.ch1_floor - g.floor_thickness),
                (hw_hm_out, g.y_him1, g.ch1_floor),
            ),
        )
    )
    parts.append(
        KilnPart(
            "himitsu roof slab",
            CAP_KIND,
            kiln.himitsu.material.text(),
            box((-hw_hm_out, g.y_dh1, z_hm_top), (hw_hm_out, g.y_him1, z_hm_top + g.himitsu_roof)),
        )
    )
    parts.extend(
        _side_wall_y(
            "himitsu wall L",
            mat,
            -hw_hm_out,
            -hw_hm,
            g.y_dh1,
            g.y_him1,
            g.ch1_floor,
            z_hm_top,
            shape,
        )
    )
    parts.extend(
        _side_wall_y(
            "himitsu wall R hatch",
            door_mat,
            hw_hm,
            hw_hm_out,
            g.y_dh1,
            g.y_him1,
            g.ch1_floor,
            z_hm_top,
            shape,
        )
    )

    # 3. Wall between himitsu & 1st chamber (y_him1 .. y_h1_1), 5 x 6x9 in flues
    out_centers = _flue_x_centers(g.dogi_back_width, g.out_flue_count, g.out_flue_width)
    parts.extend(
        _pier_wall(
            "wall-h-1",
            kiln.himitsu.material.text(),
            g.y_him1,
            g.y_h1_1,
            hw_1,
            hw_1_out,
            g.ch1_floor,
            g.out_flue_height,
            g.out_flue_width,
            out_centers,
            g.ch1_floor + g.ch1_springing,
            shape,
        )
    )

    # 4. 1st chamber (y_h1_1 .. y_ch1_1)
    c1_y0, c1_y1 = g.y_h1_1, g.y_ch1_1
    parts.append(
        KilnPart(
            "chamber-1 floor",
            FLOOR_KIND,
            mat,
            box(
                (-hw_1_out, g.y_him1, g.ch1_floor - g.floor_thickness),
                (hw_1_out, c1_y1, g.ch1_floor),
            ),
        )
    )
    c1_door_cut, c1_door_parts = _door_assembly(
        "ch1-door",
        door_mat,
        mat,
        hw_1,
        g.wall_thickness,
        g.overcoat,
        g.door_brick,
        g.door_arch,
        c1_y0 + g.ch1_door_offset,
        g.ch1_door_width,
        g.ch1_door_height,
        g.ch1_floor,
        shape,
        c1_y0 + g.ch1_takiguchi_offset,
        g.ch1_floor + g.ch1_takiguchi_height,
        g.ch1_takiguchi_diameter,
    )
    c1_spy_cut = box(
        (
            hw_1 - 0.04,
            c1_y0 + g.ch1_spy_offset - g.ch1_spy_width / 2,
            g.ch1_floor + g.ch1_spy_height_up - g.ch1_spy_height / 2,
        ),
        (
            hw_1_out + g.overcoat + 0.06,
            c1_y0 + g.ch1_spy_offset + g.ch1_spy_width / 2,
            g.ch1_floor + g.ch1_spy_height_up + g.ch1_spy_height / 2,
        ),
    )
    cutters.extend([c1_door_cut, c1_spy_cut])
    parts.extend(c1_door_parts)
    c1_n_arc = _chamber_n_arc(g.ch1_arch, g.brick_thickness)
    c1_in_curve = _arch_curve_pts(g.ch1_arch, c1_y0, c1_n_arc, 0.0, steps=6)
    c1_gable_env = along_profile(
        [(c1_y0, g.ch1_floor - 0.02), *c1_in_curve, (c1_y1, g.ch1_floor - 0.02)],
        -hw_1_out - 0.02,
        hw_1_out + 0.02,
    )
    c1_gable_trim = (g.ch1_floor + g.ch1_springing, c1_gable_env)
    parts.extend(
        _side_wall_y(
            "chamber-1 wall L",
            mat,
            -hw_1_out,
            -hw_1,
            c1_y0,
            c1_y1,
            g.ch1_floor,
            g.ch1_floor + g.ch1_crown,
            shape,
            arch_trim=c1_gable_trim,
        )
    )
    parts.extend(
        _side_wall_y(
            "chamber-1 wall R",
            mat,
            hw_1,
            hw_1_out,
            c1_y0,
            c1_y1,
            g.ch1_floor,
            g.ch1_floor + g.ch1_crown,
            shape,
            (c1_door_cut, c1_spy_cut),
            arch_trim=c1_gable_trim,
        )
    )
    y_mid_split = c1_y1 + g.wall_between * 0.5
    parts.extend(
        _chamber_vault(
            "chamber-1",
            mat,
            g.ch1_arch,
            c1_y0,
            hw_1,
            g.arch_thickness,
            g.wall_thickness,
            g.brick_length,
            g.brick_thickness,
            cutters=(c1_door_cut, c1_spy_cut),
            y_clip=(g.y_him1, y_mid_split),
        )
    )
    # 1st chamber shelf stack set back by himichi trough behind wall-h-1
    y_st0 = c1_y0 + g.himichi_width + (g.ch1_length - g.himichi_width - g.shelf_width) / 2
    post_h1 = min(g.ch1_springing * 0.72, 0.55)
    for col_x in (-hw_1 * 0.62, -hw_1 * 0.18, hw_1 * 0.18, hw_1 * 0.62):
        parts.append(
            KilnPart(
                f"ch1 post {col_x:.2f}",
                POST_KIND,
                kiln.setting.post_material.text(),
                box(
                    (col_x - g.post_size / 2, y_st0, g.ch1_floor),
                    (col_x + g.post_size / 2, y_st0 + g.shelf_width, g.ch1_floor + post_h1),
                ),
            )
        )
    parts.append(
        KilnPart(
            "ch1 top ware shelf",
            SHELF_KIND,
            kiln.setting.shelf_material.text(),
            box(
                (-hw_1 * 0.78, y_st0, g.ch1_floor + post_h1),
                (hw_1 * 0.78, y_st0 + g.shelf_width, g.ch1_floor + post_h1 + g.shelf_thickness),
            ),
        )
    )

    # 5. Wall between 1st chamber & kedo (y_ch1_1 .. y_mid1), 6 x 6x9 in flues at kedo floor
    mid_centers = _flue_x_centers(g.kedo_width, g.mid_flue_count, g.mid_flue_width)
    parts.extend(
        _pier_wall(
            "wall-1-kedo",
            mat,
            c1_y1,
            g.y_mid1,
            hw_1,
            hw_1_out,
            g.kedo_floor,
            g.mid_flue_height,
            g.mid_flue_width,
            mid_centers,
            g.ch1_floor + g.ch1_springing,
            shape,
            z_top_back=g.kedo_floor + g.kedo_springing,
        )
    )
    # Step riser block bridging ch1 floor height to kedo floor height under wall-1-kedo
    parts.append(
        KilnPart(
            "wall-1-kedo step riser",
            WALL_KIND,
            mat,
            box((-hw_1_out, c1_y1, g.ch1_floor), (hw_1_out, g.y_mid1, g.kedo_floor)),
        )
    )

    # 6. Kedo chamber (y_mid1 .. y_kedo1)
    k_y0, k_y1 = g.y_mid1, g.y_kedo1
    parts.append(
        KilnPart(
            "kedo floor",
            FLOOR_KIND,
            mat,
            box(
                (-hw_k_out, k_y0, g.kedo_floor - g.floor_thickness), (hw_k_out, k_y1, g.kedo_floor)
            ),
        )
    )
    k_door_cut, k_door_parts = _door_assembly(
        "kedo-door",
        door_mat,
        mat,
        hw_k,
        g.wall_thickness,
        g.overcoat,
        g.door_brick,
        g.door_arch,
        k_y0 + g.kedo_door_offset,
        g.kedo_door_width,
        g.kedo_door_height,
        g.kedo_floor,
        shape,
        k_y0 + g.kedo_takiguchi_offset,
        g.kedo_floor + g.kedo_takiguchi_height,
        g.kedo_takiguchi_diameter,
    )
    k_spy_cut = box(
        (
            hw_k - 0.04,
            k_y0 + g.kedo_spy_offset - g.kedo_spy_width / 2,
            g.kedo_floor + g.kedo_spy_height_up - g.kedo_spy_height / 2,
        ),
        (
            hw_k_out + g.overcoat + 0.06,
            k_y0 + g.kedo_spy_offset + g.kedo_spy_width / 2,
            g.kedo_floor + g.kedo_spy_height_up + g.kedo_spy_height / 2,
        ),
    )
    cutters.extend([k_door_cut, k_spy_cut])
    parts.extend(k_door_parts)
    k_n_arc = _chamber_n_arc(g.kedo_arch, g.brick_thickness)
    k_in_curve = _arch_curve_pts(g.kedo_arch, k_y0, k_n_arc, 0.0, steps=6)
    k_gable_env = along_profile(
        [(k_y0, g.kedo_floor - 0.02), *k_in_curve, (k_y1, g.kedo_floor - 0.02)],
        -hw_k_out - 0.02,
        hw_k_out + 0.02,
    )
    k_gable_trim = (g.kedo_floor + g.kedo_springing, k_gable_env)
    parts.extend(
        _side_wall_y(
            "kedo wall L",
            mat,
            -hw_k_out,
            -hw_k,
            k_y0,
            k_y1,
            g.kedo_floor,
            g.kedo_floor + g.kedo_crown,
            shape,
            arch_trim=k_gable_trim,
        )
    )
    parts.extend(
        _side_wall_y(
            "kedo wall R",
            mat,
            hw_k,
            hw_k_out,
            k_y0,
            k_y1,
            g.kedo_floor,
            g.kedo_floor + g.kedo_crown,
            shape,
            (k_door_cut, k_spy_cut),
            arch_trim=k_gable_trim,
        )
    )
    parts.extend(
        _chamber_vault(
            "kedo",
            mat,
            g.kedo_arch,
            k_y0,
            hw_k,
            g.arch_thickness,
            g.wall_thickness,
            g.brick_length,
            g.brick_thickness,
            y_clip=(y_mid_split, g.y_kexit1),
        )
    )
    return parts, cutters


def _stack_and_chimney(g: BizenGeometry, kiln: BizenKiln) -> tuple[list[KilnPart], bd.Part]:
    """Kedo exit wall, 3 ft 6 in converging collector stack with damper, and 25 ft round chimney."""
    st_mat = kiln.stack.material.text()
    cm_mat = kiln.chimney.material.text()
    shape = laid.Shape("bizen-brick", g.brick_length, g.brick_width, g.brick_thickness)
    hw_k = g.kedo_width / 2
    hw_k_out = hw_k + g.wall_thickness
    parts: list[KilnPart] = []

    # 1. Exit pier wall (y_kedo1 .. y_kexit1), 5 x 6x10 in flues at kedo_floor
    ex_centers = _flue_x_centers(g.kedo_width, g.exit_flue_count, g.exit_flue_width)
    z_st_top = g.kedo_floor + g.throat_height
    parts.extend(
        _pier_wall(
            "wall-k-stack",
            st_mat,
            g.y_kedo1,
            g.y_kexit1,
            hw_k,
            hw_k_out,
            g.kedo_floor,
            g.exit_flue_height,
            g.exit_flue_width,
            ex_centers,
            g.kedo_floor + g.kedo_springing,
            shape,
        )
    )

    # 2. Converging collector stack (8 smoothly tapered slices from y_kexit1 .. y_stack1)
    dm_y = g.y_kexit1 + g.damper_offset
    hw_dm = (
        max(
            g.stack_half_width(dm_y - g.damper_thickness / 2),
            g.stack_half_width(dm_y + g.damper_thickness / 2),
        )
        + 0.02
    )
    dm_cutter = box(
        (-hw_dm - 0.005, dm_y - g.damper_thickness / 2 - 0.004, g.kedo_floor),
        (
            hw_dm + 0.005,
            dm_y + g.damper_thickness / 2 + 0.004,
            g.kedo_floor + g.damper_height + 0.05,
        ),
    )
    n_sl = 8
    sl_dy = g.stack_length / n_sl
    for s in range(n_sl):
        y0 = g.y_kexit1 + s * sl_dy
        y1 = g.y_kexit1 + (s + 1) * sl_dy
        hw0 = g.stack_half_width(y0)
        hw1 = g.stack_half_width(y1)
        hw0_out = hw0 + g.wall_thickness
        hw1_out = hw1 + g.wall_thickness
        parts.append(
            KilnPart(
                f"stack floor {s + 1}",
                FLOOR_KIND,
                st_mat,
                prism(
                    [(-hw0_out, y0), (hw0_out, y0), (hw1_out, y1), (-hw1_out, y1)],
                    g.kedo_floor - g.floor_thickness,
                    g.floor_thickness,
                ),
            )
        )
        for tag, pts_s in (
            ("L", [(-hw0_out, y0), (-hw0, y0), (-hw1, y1), (-hw1_out, y1)]),
            ("R", [(hw0, y0), (hw0_out, y0), (hw1_out, y1), (hw1, y1)]),
        ):
            w_raw = prism(pts_s, g.kedo_floor, g.throat_height)
            for idx, sol in enumerate(_cut_solid(w_raw, dm_cutter), start=1):
                suffix = "" if idx == 1 else f".{idx}"
                parts.append(KilnPart(f"stack wall {tag} {s + 1}{suffix}", WALL_KIND, st_mat, sol))
        roof_raw = prism(
            [(-hw0_out, y0), (hw0_out, y0), (hw1_out, y1), (-hw1_out, y1)],
            z_st_top,
            g.stack_roof,
        )
        for idx, sol in enumerate(_cut_solid(roof_raw, dm_cutter), start=1):
            parts.append(KilnPart(f"stack roof {s + 1}.{idx}", CAP_KIND, st_mat, sol))

    # Vertical sliding flue damper slab seated on stack floor
    parts.append(
        KilnPart(
            "flue damper plate",
            DAMPER_KIND,
            DAMPER_MAT,
            box(
                (-hw_dm, dm_y - g.damper_thickness / 2, g.kedo_floor),
                (hw_dm, dm_y + g.damper_thickness / 2, g.kedo_floor + g.damper_height),
            ),
        )
    )

    # 3. Round chimney stack pedestal & 25 ft shaft drums (y_stack1 .. brick_length_total)
    yc = g.y_chimney_center
    r_bore = g.bore_diameter / 2
    r_out_base = g.chimney_base_width / 2
    pedestal_raw = box(
        (-r_out_base, g.y_stack1, g.kedo_floor - g.floor_thickness),
        (r_out_base, g.brick_length_total, g.kedo_floor + g.chimney_base_height),
    )
    vert_bore = cylinder_at(
        (0.0, yc, g.kedo_floor - 0.02),
        (0.0, 0.0, 1.0),
        r_bore,
        g.chimney_top_z - g.kedo_floor + 0.1,
    )
    horiz_entry = box(
        (-r_bore, g.y_stack1 - 0.05, g.kedo_floor),
        (r_bore, yc + 0.02, g.kedo_floor + g.throat_height),
    )
    for sol in _cut_solid(pedestal_raw, (vert_bore, horiz_entry)):
        parts.append(KilnPart("chimney base", CHIMNEY_BASE_KIND, cm_mat, sol))

    z_shaft0 = g.kedo_floor + g.chimney_base_height
    shaft_h = g.chimney_top_z - z_shaft0
    r_shaft_out = r_bore + g.chimney_wall
    n_drums = max(6, round(shaft_h / 0.6))
    dz_drum = shaft_h / n_drums
    for d in range(n_drums):
        z0 = z_shaft0 + d * dz_drum
        outer_c = cylinder_at((0.0, yc, z0), (0.0, 0.0, 1.0), r_shaft_out, dz_drum)
        inner_c = cylinder_at((0.0, yc, z0 - 0.01), (0.0, 0.0, 1.0), r_bore, dz_drum + 0.02)
        for sol in _cut_solid(outer_c, inner_c):
            parts.append(KilnPart(f"chimney shaft {d + 1}", CHIMNEY_KIND, cm_mat, sol))

    return parts, dm_cutter


def _hillside_and_overcoat(
    g: BizenGeometry,
    cutters: tuple[bd.Part, ...],
) -> list[KilnPart]:
    """Sloped hillside earth base under chamber floors and 3 in clay-straw-earth overcoat."""
    parts: list[KilnPart] = []
    # Earth foundation slab cleanly supporting all chambers from z = -6 in up to floor bottoms
    z_sub = -0.15
    hw_dg_out = g.dogi_back_width / 2 + g.wall_thickness
    hw_1_out = g.ch1_width / 2 + g.wall_thickness
    hw_k_out = g.kedo_width / 2 + g.wall_thickness
    parts.extend(
        [
            KilnPart(
                "hillside dogi hearth base",
                HILL_KIND,
                FILL_MAT,
                box((-hw_dg_out, 0.0, z_sub), (hw_dg_out, g.y_dh0, 0.0)),
            ),
            KilnPart(
                "hillside himitsu base",
                HILL_KIND,
                FILL_MAT,
                box(
                    (-g.dogi_back_width / 2 - g.wall_thickness, g.y_dh0, z_sub),
                    (
                        g.dogi_back_width / 2 + g.wall_thickness,
                        g.y_him1,
                        g.ch1_floor - g.floor_thickness,
                    ),
                ),
            ),
            KilnPart(
                "hillside chamber-1 base",
                HILL_KIND,
                FILL_MAT,
                box(
                    (-hw_1_out, g.y_him1, z_sub),
                    (hw_1_out, g.y_ch1_1, g.ch1_floor - g.floor_thickness),
                ),
            ),
            KilnPart(
                "hillside wall-1-kedo base",
                HILL_KIND,
                FILL_MAT,
                box(
                    (-hw_1_out, g.y_ch1_1, z_sub),
                    (hw_1_out, g.y_mid1, g.ch1_floor),
                ),
            ),
            KilnPart(
                "hillside kedo base",
                HILL_KIND,
                FILL_MAT,
                box(
                    (-hw_k_out, g.y_mid1, z_sub),
                    (hw_k_out, g.y_stack1, g.kedo_floor - g.floor_thickness),
                ),
            ),
            KilnPart(
                "hillside chimney base",
                HILL_KIND,
                FILL_MAT,
                box(
                    (-g.chimney_base_width / 2, g.y_stack1, z_sub),
                    (
                        g.chimney_base_width / 2,
                        g.brick_length_total,
                        g.kedo_floor - g.floor_thickness,
                    ),
                ),
            ),
        ]
    )

    if g.overcoat <= 1e-6:
        return parts

    ov = g.overcoat

    # Himitsu flat roof overcoat spanning wall-d-h + himitsu cap (y_dh0 .. y_him1)
    z_hm_top = g.ch1_floor + g.himitsu_height + g.himitsu_roof
    parts.append(
        KilnPart(
            "himitsu roof overcoat",
            OVERCOAT_KIND,
            OVERCOAT_MAT,
            box((-hw_dg_out, g.y_dh0, z_hm_top), (hw_dg_out, g.y_him1, z_hm_top + ov)),
        )
    )

    # Overcoat skirts + closed gable lunettes outside walls of 1st chamber & kedo
    c1_y0 = g.y_h1_1
    k_y0 = g.y_mid1
    y_mid_split = g.y_ch1_1 + g.wall_between * 0.5

    c1_n_arc = _chamber_n_arc(g.ch1_arch, g.brick_thickness)
    ext_1 = _arch_curve_pts(g.ch1_arch, c1_y0, c1_n_arc, g.arch_thickness, steps=6)
    z_c1_bot = g.ch1_floor - g.floor_thickness
    y_lo_1, y_hi_1 = min(g.y_him1, ext_1[0][0]) - 0.1, max(y_mid_split, ext_1[-1][0]) + 0.1
    c1_ov_pts = [
        (y_lo_1, z_c1_bot),
        (y_lo_1, g.ch1_arch.springing),
        *ext_1,
        (y_hi_1, g.ch1_arch.springing),
        (y_hi_1, z_c1_bot),
    ]
    c1_ov_clip = box(
        (-hw_1_out - ov - 0.05, g.y_him1, z_c1_bot),
        (
            hw_1_out + ov + 0.05,
            y_mid_split,
            g.ch1_arch.springing + g.ch1_arch.rise + g.arch_thickness + 0.1,
        ),
    )
    for tag, xa, xb in (("L", -hw_1_out - ov, -hw_1_out), ("R", hw_1_out, hw_1_out + ov)):
        raw = along_profile(c1_ov_pts, xa, xb)
        for clipped in _common_parts(raw, c1_ov_clip):
            for idx, s in enumerate(_cut_solid(clipped, cutters), start=1):
                parts.append(
                    KilnPart(f"chamber-1 overcoat {tag}.{idx}", OVERCOAT_KIND, OVERCOAT_MAT, s)
                )

    k_n_arc = _chamber_n_arc(g.kedo_arch, g.brick_thickness)
    ext_k = _arch_curve_pts(g.kedo_arch, k_y0, k_n_arc, g.arch_thickness, steps=6)
    y_lo_k, y_hi_k = min(y_mid_split, ext_k[0][0]) - 0.1, max(g.y_kexit1, ext_k[-1][0]) + 0.1
    k_ov_pts = [
        (y_lo_k, g.kedo_arch.springing - 0.05),
        (y_lo_k, g.kedo_arch.springing),
        *ext_k,
        (y_hi_k, g.kedo_arch.springing),
        (y_hi_k, g.kedo_arch.springing - 0.05),
    ]
    k_ov_clip = box(
        (-hw_k_out - ov - 0.05, y_mid_split, g.kedo_arch.springing),
        (
            hw_k_out + ov + 0.05,
            g.y_kexit1,
            g.kedo_arch.springing + g.kedo_arch.rise + g.arch_thickness + 0.1,
        ),
    )
    for tag, xa, xb in (("L", -hw_k_out - ov, -hw_k_out), ("R", hw_k_out, hw_k_out + ov)):
        skirt = box(
            (xa, k_y0, g.kedo_floor - g.floor_thickness), (xb, g.y_kexit1, g.kedo_arch.springing)
        )
        for idx, s in enumerate(_cut_solid(skirt, cutters), start=1):
            parts.append(KilnPart(f"kedo overcoat {tag}.{idx}", OVERCOAT_KIND, OVERCOAT_MAT, s))
        gable_raw = along_profile(k_ov_pts, xa, xb)
        for g_i, clipped in enumerate(_common_parts(gable_raw, k_ov_clip), start=1):
            for idx, s in enumerate(_cut_solid(clipped, cutters), start=1):
                parts.append(
                    KilnPart(
                        f"kedo gable overcoat {tag}.{g_i}.{idx}", OVERCOAT_KIND, OVERCOAT_MAT, s
                    )
                )

    # Vault overcoats over chamber-1 and kedo matching underlying brick vertices exactly
    for cname, arch, y0, hw_out, yc_lo, yc_hi in (
        ("chamber-1", g.ch1_arch, c1_y0, hw_1_out, g.y_him1, y_mid_split),
        ("kedo", g.kedo_arch, k_y0, hw_k_out, y_mid_split, g.y_kexit1),
    ):
        ov_clip = box(
            (-hw_out - ov - 0.1, yc_lo, arch.springing - 0.02),
            (hw_out + ov + 0.1, yc_hi, arch.springing + arch.rise + g.arch_thickness + ov + 0.1),
        )
        n_arc = _chamber_n_arc(arch, g.brick_thickness)
        n_chunks = 6
        for c_i in range(n_chunks):
            m0 = (n_arc * c_i) // n_chunks
            m1 = (n_arc * (c_i + 1)) // n_chunks
            if m1 <= m0:
                continue
            in_th = [math.pi * (m + s / 6) / n_arc for m in range(m0, m1) for s in range(6)] + [
                math.pi * m1 / n_arc
            ]
            pts = [arch.point_and_normal(th, g.arch_thickness)[:2] for th in in_th] + [
                arch.point_and_normal(th, g.arch_thickness + ov)[:2] for th in reversed(in_th)
            ]
            raw_ov = along_profile([(y0 + u, z) for u, z in pts], -hw_out - ov, hw_out + ov)
            for clipped_sol in _common_parts(raw_ov, ov_clip):
                for idx, piece_sol in enumerate(_cut_solid(clipped_sol, cutters), start=1):
                    parts.append(
                        KilnPart(
                            f"{cname} arch overcoat {c_i + 1}.{idx}",
                            OVERCOAT_KIND,
                            OVERCOAT_MAT,
                            piece_sol,
                        )
                    )

    # Tapered dogi vault overcoat rings lofted smoothly matching underlying voussoirs
    dy_dg = (g.y_dh0 - g.y_front) / 8
    for r_idx in range(8):
        y0 = g.y_front + r_idx * dy_dg
        y1 = g.y_front + (r_idx + 1) * dy_dg
        for k in range(13):
            th0 = math.pi * k / 13
            th1 = math.pi * (k + 1) / 13
            sol = _dogi_ring_loft(
                g, y0, y1, th0, th1, g.arch_thickness, g.arch_thickness + ov, steps=4
            )
            for idx, piece_sol in enumerate(_cut_solid(sol, cutters), start=1):
                parts.append(
                    KilnPart(
                        f"dogi overcoat {r_idx + 1}.{k + 1}.{idx}",
                        OVERCOAT_KIND,
                        OVERCOAT_MAT,
                        piece_sol,
                    )
                )

    return parts


def build(kiln: BizenKiln) -> Solid[BizenGeometry]:
    """Assemble Kei Fujiwara's Bizen kiln brick-by-brick with zero overlaps."""
    g = BizenGeometry.of(kiln)
    parts: list[KilnPart] = []

    dg_parts, dg_cuts = _dogi_parts(g, kiln)
    hm_ch_parts, ch_cuts = _himitsu_and_chambers(g, kiln)
    st_parts, dm_cut = _stack_and_chimney(g, kiln)

    parts.extend(dg_parts)
    parts.extend(hm_ch_parts)
    parts.extend(st_parts)
    parts.extend(_hillside_and_overcoat(g, (*dg_cuts, *ch_cuts, dm_cut)))

    return Solid(g, tuple(parts))
