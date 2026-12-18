"""Multi-chamber wood-fired climbing kiln (noborigama / Kyoto Bidai type), built in brick courses.

Designed from Kyoto Bidai (Olsen, The Kiln Book, 4th ed., pp.94-97 Figs. 4-36..4-43 and
pp.200-201 Fig. 8-7), and generalizable across any N-chamber slope-stepped climbing kiln:

- **Hillside substructure:** level ash-pit foundation, sloped ``SHAPED GROUND`` behind the
  retaining wall, and stepped earth terraces supporting each chamber and rear chimney base.
- **D-plan firebox:** semicircular brick front and side wall + overcoat, separated ``AIR`` and
  ``STOKING`` mouths around a masonry lintel block, 20 in retaining wall, and fanned fireclay
  grate bars either side of an open central strip.
- **Chambers & partition cross-walls:** running-bond brick courses with floor-level inlet,
  transfer, and exit flues; pointed flame-diffusing pier noses projecting from the first
  partition into the firebox; and offset-crown (``x_crown``) two-quarter-ellipse tatami vaults
  laid in staggered bricks under a continuous clay-straw-earth overcoat.
- **All working ports & spy holes:** round-headed doorways (left, right, or both sides,
  ``Fig. 4-36`` & ``Fig. 4-41``) closed with coursed removable bricking, upper side-wall
  ``SPYHOLE``s (``56 in`` above chamber 2 floor), ``aizashiguchi`` side stoke ports with
  brick-seated plugs, and radial vault ``VAPOR HOLES`` bored cleanly through arch bricks and
  overcoat.
- **Rear full-width channel chimney:** coursed brick dividing webs forming 6 square flue channels
  under a continuous cover slab over a horizontal rear outlet slot, plus steel buckstay bracing.

Coordinate frame: x across width (-W/2 left to +W/2 right when standing in front of firebox looking
toward chimney), y along draft from outer firebox nose (0) to rear chimney brick, z up from ash-pit
floor (0). Lengths are m.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

import build123d as bd

from kilndesigner.resolved import laid, steel
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.solid import (
    MM,
    AsymmetricArch,
    KilnPart,
    Solid,
    along_profile,
    box,
    common,
    cylinder_at,
    prism,
    profile,
)
from kilndesigner.resolved.steel import Member, angle

HILL_MAT = "clay-straw-earth-overcoat"
GRATE_MAT = "firebrick-medium-duty-smithfield"
FURN_MAT = "mullite kiln shelf"
POST_MAT = "firebrick-high-duty-jet-dp"

HILL_KIND = "hillside"
FLOOR_KIND = "floor"
FIREBOX_KIND = "firebox"
PORT_KIND = "port-block"
GRATE_KIND = "grate"
WALL_KIND = "wall"
PIER_KIND = "pier"
DOOR_KIND = "door"
ARCH_KIND = "arch"
OVERCOAT_KIND = "overcoat"
PLUG_KIND = "plug"
SHELF_KIND = "shelf"
POST_KIND = "post"
CHIMNEY_KIND = "chimney"
CAP_KIND = "cap"
STEEL_KIND = "steel"

MIN_PIECE_M3 = 1e-6


def _laid_as(bricks: Sequence[laid.Brick], kind: str) -> list[KilnPart]:
    """Convert laid bricks into KilnParts keeping unique names under one ``kind``."""
    return [KilnPart(p.name, kind, p.material, p.solid) for p in laid.parts(bricks)]


class BrickModule(Strict):
    """Standard or vernacular brick module used for walls, partitions, and piers."""

    length: Value
    width: Value
    thickness: Value


class ClimbingFirebox(Strict):
    """D-plan semicircular front firebox with ash pit, lintel, grate bars, and vaulted hood."""

    length: Value  # front brick face to wall-fb-1 front face
    front_wall: Value  # radial brick wall thickness round the semicircular front
    air_width: Value
    air_height: Value
    lintel: Value  # masonry height separating AIR and STOKING
    stoke_width: Value
    stoke_height: Value
    pit_length: Value  # ash pit from inner front face to retaining wall
    pit_depth: Value  # retaining wall height from ash-pit floor
    retaining_wall: Value
    springing: Value  # upright firebox wall height from base
    crown: Value  # firebox vault inside crown from base
    arch_thickness: Value
    grate_width: Value  # one fireclay grate bar's width
    grate_depth: Value  # one bar's thickness
    grate_bars_each_side: Value  # count each side of open center strip
    grate_strip: Value  # center unbarred width
    material: Value
    dome_material: Value | None = None
    side_stoke_width: Value | None = None
    side_stoke_height: Value | None = None
    side_stoke_z: Value | None = None
    side_stoke_y: Value | None = None


class ClimbingChambers(Strict):
    """Chamber array stepping up the hillside, with offset-crown tatami vaults."""

    count: Value
    width: Value  # inside width across all chambers
    lengths: list[Value]
    floors: list[Value]  # floor top z from base at each chamber's front
    springings: list[Value]  # arch springing above each chamber's floor
    crowns: list[Value]  # arch inside crown above each chamber's floor
    peak_shares: list[Value]  # crown position along each chamber's length (0..1)
    arch_thickness: Value
    wall_side: Value
    floor_thickness: Value
    material: Value
    arch_material: Value | None = None
    side_drops: list[Value] | None = None  # transverse drop from centerline crown to side walls


class ClimbingPartitions(Strict):
    """Shared cross-walls pierced by floor-level flues and front flame-diffusing piers."""

    front_thickness: Value  # wall-fb-1
    thicknesses: list[Value]  # wall-1-2 .. wall-(n-1)-n
    flue_counts: list[Value]  # fb-1, 1-2, ..., (n-1)-n, exit
    flue_widths: list[Value]
    flue_height: Value
    diffuser_piers: Value  # middle pointed triangular piers projecting into firebox
    diffuser_projection: Value
    material: Value


class ClimbingDoors(Strict):
    """Side doorways (arched or flat slab lintel) closed with removable bricking."""

    side: Value  # 'left' (-x), 'right' (+x), or 'both' looking from firebox toward chimney
    width: Value
    height: Value  # from chamber floor to crown (arch) or lintel soffit (lintel)
    offset_from_front: Value  # jamb behind front partition inner face
    brick_thickness: Value  # closure bricking thickness
    arch_thickness: Value  # semicircular brick ring or flat lintel slab thickness
    material: Value
    head: Value | None = None  # 'arch' (default) or 'lintel'


class ClimbingPorts(Strict):
    """Radial vault vapour holes, upper side-wall spyholes, side/door stoke holes, and peeps."""

    vapour_per_chamber: Value  # radial ports across vault back flank (0 if none)
    vapour_diameter: Value
    vapour_shares: list[Value]  # position along each chamber (0..1)
    spy_diameter: Value  # upper side-wall spyholes under vault intrados (Fig. 4-36 / Fig. 4-41)
    spy_sills: list[Value]  # bottom edge height above each chamber floor (56 in in ch 2)
    spy_shares: list[Value]  # longitudinal share along each chamber (0..1)
    stoke_diameter: Value  # aizashiguchi side stoke hole or door-bricking stoke hole
    stoke_height: Value  # center above chamber floor
    stoke_offset: Value  # along chamber from front partition
    cone_peeps_per_door: Value  # optional cone spy holes in each closed doorway
    cone_peep_diameter: Value
    cone_peep_heights: list[Value]  # heights above chamber floor
    material: Value
    stoke_host: Value | None = None  # 'wall' (default) or 'door'


class ClimbingChimney(Strict):
    """Full-width rear multi-flue channel chimney with rear outlet slot and cover."""

    back_block: Value  # solid step from last chamber floor to chimney base
    wall_between: Value  # wall-3-c thickness
    flue_depth: Value  # front-to-back channel depth
    flues: Value  # vertical flue count across chamber width
    web_thickness: Value  # dividing brick webs between vertical flues
    back_wall_height: Value  # from chimney base to rear outlet sill
    back_wall_thickness: Value
    outlet_height: Value  # horizontal rear slot below cover slab
    cap_thickness: Value  # top cover slab resting on webs and walls
    material: Value


class ClimbingOvercoat(Strict):
    """Clay-straw-earth overcoat insulated jacket wrapping arches and exposed masonry."""

    thickness: Value
    ground_hours: Value
    material: Value


class ClimbingSetting(Strict):
    """Ware shelves and posts standing on each chamber's floor."""

    shelf_length: Value
    shelf_width: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value
    layer_clear: Value
    end_clear: Value
    side_clear: Value


class ClimbingFrame(Strict):
    """Angle-iron buckstays and top tie-rods bracing the climbing chambers and chimney."""

    angle: Value
    buckstays_per_side: Value
    material_label: Value  # steel ASTM note carried as provenance value


class ClimbingShell(Strict):
    brick_emissivity: Value


class ClimbingFire(Strict):
    moisture: Value
    heating_value: Value
    air_ratio: Value
    reducing_ratio: Value
    reduce_from: Value
    climb: Value


class ClimbingPrinted(Strict):
    """Printed finished dimensions checked in report (never inputs)."""

    overall_length: Value | None = None
    inside_width: Value | None = None
    chimney_base: Value | None = None
    chimney_top: Value | None = None
    chamber_length: Value | None = None
    chamber_crown: Value | None = None
    firebox_crown: Value | None = None


class ClimbingKiln(Resolved):
    """An N-chamber wood-fired climbing kiln with D-plan firebox and multi-flue rear chimney."""

    kind: Literal["climbing"]
    brick: BrickModule
    firebox: ClimbingFirebox
    chambers: ClimbingChambers
    partitions: ClimbingPartitions
    doors: ClimbingDoors
    ports: ClimbingPorts
    chimney: ClimbingChimney
    overcoat: ClimbingOvercoat
    setting: ClimbingSetting
    frame: ClimbingFrame
    shell: ClimbingShell
    fire: ClimbingFire
    load: Load
    site: Site
    rating: Rating
    printed: ClimbingPrinted = ClimbingPrinted()


@dataclass(frozen=True)
class ClimbingGeometry:
    """Every physical extent worked in metres and checked for masonry/clearance buildability."""

    brick_length: float
    brick_width: float
    brick_thickness: float
    brick_shape: laid.Shape
    # Firebox
    fb_length: float
    fb_front_wall: float
    fb_inside_length: float
    air_width: float
    air_height: float
    lintel: float
    stoke_width: float
    stoke_height: float
    pit_length: float
    pit_depth: float
    retaining_wall: float
    fb_springing: float
    fb_crown: float
    fb_arch: float
    grate_width: float
    grate_depth: float
    grate_bars_each_side: int
    grate_strip: float
    fb_side_stoke: tuple[float, float, float, float] | None
    # Chambers
    n_chambers: int
    width: float
    lengths: tuple[float, ...]
    floors: tuple[float, ...]
    springings: tuple[float, ...]
    crowns: tuple[float, ...]
    side_drops: tuple[float, ...]
    peak_shares: tuple[float, ...]
    arch_thickness: float
    wall_side: float
    floor_thickness: float
    # Partitions
    front_partition: float
    partition_thicknesses: tuple[float, ...]
    flue_counts: tuple[int, ...]
    flue_widths: tuple[float, ...]
    flue_height: float
    diffuser_piers: int
    diffuser_projection: float
    # Doors & ports
    door_side: Literal["left", "right", "both"]
    door_head: Literal["arch", "lintel"]
    door_width: float
    door_height: float
    door_offset: float
    door_brick: float
    door_arch: float
    vapour_per_chamber: int
    vapour_diameter: float
    vapour_shares: tuple[float, ...]
    spy_diameter: float
    spy_sills: tuple[float, ...]
    spy_shares: tuple[float, ...]
    stoke_host: Literal["wall", "door"]
    side_stoke_diameter: float
    side_stoke_height: float
    side_stoke_offset: float
    cone_peeps_per_door: int
    cone_peep_diameter: float
    cone_peep_heights: tuple[float, ...]
    # Chimney & overcoat & setting & frame
    back_block: float
    wall_between: float
    chimney_flue_depth: float
    chimney_flues: int
    chimney_web: float
    chimney_back_height: float
    chimney_back_wall: float
    chimney_outlet: float
    chimney_cap: float
    overcoat: float
    shelf_length: float
    shelf_width: float
    shelf_thickness: float
    setting_tiers: int
    post_size: float
    layer_clear: float
    end_clear: float
    side_clear: float
    angle_name: str
    buckstays_per_side: int
    # Derived envelopes & coordinates
    chamber_y0: tuple[float, ...]
    chamber_y1: tuple[float, ...]
    partition_y0: tuple[float, ...]
    partition_y1: tuple[float, ...]
    chimney_y0: float
    chimney_y1: float
    chimney_base_z: float
    chimney_top_z: float
    brick_length_total: float
    overall_length: float
    outer_width: float
    overall_width: float

    @classmethod
    def of(cls, kiln: ClimbingKiln) -> ClimbingGeometry:
        ch = kiln.chambers
        n = ch.count.count()
        if n < 2:
            raise ValueError(f"a climbing kiln needs at least 2 chambers, not {n}")
        lengths = tuple(v.metres() for v in ch.lengths)
        floors = tuple(v.metres() for v in ch.floors)
        springings = tuple(v.metres() for v in ch.springings)
        crowns = tuple(v.metres() for v in ch.crowns)
        side_drops = (
            tuple(v.metres() for v in ch.side_drops) if ch.side_drops is not None else (0.0,) * n
        )
        peak_shares = tuple(v.number() for v in ch.peak_shares)
        if not all(
            len(seq) == n for seq in (lengths, floors, springings, crowns, side_drops, peak_shares)
        ):
            raise ValueError("every per-chamber list must match chambers.count")

        p = kiln.partitions
        p_thick = tuple(v.metres() for v in p.thicknesses)
        flue_counts = tuple(v.count() for v in p.flue_counts)
        flue_widths = tuple(v.metres() for v in p.flue_widths)
        if len(p_thick) != n - 1 or len(flue_counts) != n + 1 or len(flue_widths) != n + 1:
            raise ValueError("partition thicknesses (n-1) or flue lists (n+1) do not match count")

        pt = kiln.ports
        vap_cnt = pt.vapour_per_chamber.count()
        vapour_shares = tuple(v.number() for v in pt.vapour_shares)
        spy_sills = tuple(v.metres() for v in pt.spy_sills)
        spy_shares = tuple(v.number() for v in pt.spy_shares)
        cone_heights = tuple(v.metres() for v in pt.cone_peep_heights)
        expected_vap = 0 if vap_cnt == 0 else n
        if len(vapour_shares) != expected_vap:
            raise ValueError("ports.vapour_shares must match chambers.count (or [] if 0)")
        if len(spy_sills) != n or len(spy_shares) != n:
            raise ValueError("ports.spy_sills and ports.spy_shares must match chambers.count")
        if len(cone_heights) != pt.cone_peeps_per_door.count():
            raise ValueError("ports.cone_peep_heights must match cone_peeps_per_door")

        fb = kiln.firebox
        fb_len = fb.length.metres()
        fb_front = fb.front_wall.metres()
        fb_in = fb_len - fb_front
        pit_len = fb.pit_length.metres()
        ret_w = fb.retaining_wall.metres()
        if fb_in <= pit_len + ret_w + 0.05:
            raise ValueError("firebox inside length leaves no room for sloped mound behind pit")
        if (
            fb.air_height.metres() + fb.lintel.metres() + fb.stoke_height.metres()
            > fb.springing.metres()
        ):
            raise ValueError("firebox front openings rise past springing")
        if fb.crown.metres() <= fb.springing.metres():
            raise ValueError("firebox crown must exceed springing")
        fb_ss_vals = (fb.side_stoke_width, fb.side_stoke_height, fb.side_stoke_z, fb.side_stoke_y)
        if any(v is not None for v in fb_ss_vals) and not all(v is not None for v in fb_ss_vals):
            raise ValueError("firebox side_stoke fields must all be set or all omitted")
        fb_side_stoke: tuple[float, float, float, float] | None = None
        if all(v is not None for v in fb_ss_vals):
            fsw = fb_ss_vals[0].metres()  # type: ignore[union-attr]
            fsh = fb_ss_vals[1].metres()  # type: ignore[union-attr]
            fsz = fb_ss_vals[2].metres()  # type: ignore[union-attr]
            fsy = fb_ss_vals[3].metres()  # type: ignore[union-attr]
            if (
                fsw <= 0
                or fsh <= 0
                or fsz < 0.02
                or fsz + fsh > fb.springing.metres() - 0.02
                or fsy - fsw / 2 < fb_front + 0.02
                or fsy + fsw / 2 > fb_len - 0.02
            ):
                raise ValueError("firebox side stoke hole outside upright dogi wall")
            fb_side_stoke = (fsw, fsh, fsz, fsy)

        side_raw = kiln.doors.side.text().strip().lower()
        if side_raw not in ("left", "right", "both"):
            raise ValueError("doors.side must be 'left', 'right', or 'both'")
        door_side: Literal["left", "right", "both"] = (
            "both" if side_raw == "both" else ("left" if side_raw == "left" else "right")
        )
        head_raw = kiln.doors.head.text().strip().lower() if kiln.doors.head is not None else "arch"
        if head_raw not in ("arch", "lintel"):
            raise ValueError("doors.head must be 'arch' or 'lintel'")
        door_head: Literal["arch", "lintel"] = "lintel" if head_raw == "lintel" else "arch"

        host_raw = pt.stoke_host.text().strip().lower() if pt.stoke_host is not None else "wall"
        if host_raw not in ("wall", "door"):
            raise ValueError("ports.stoke_host must be 'wall' or 'door'")
        stoke_host: Literal["wall", "door"] = "door" if host_raw == "door" else "wall"

        door_w = kiln.doors.width.metres()
        door_h = kiln.doors.height.metres()
        door_off = kiln.doors.offset_from_front.metres()
        door_arch = kiln.doors.arch_thickness.metres()
        if door_w <= 0 or (door_head == "arch" and door_h < door_w / 2) or door_h <= 0:
            raise ValueError("door width/height invalid for head shape")

        st_r = pt.stoke_diameter.metres() / 2
        st_off = pt.stoke_offset.metres()
        st_h = pt.stoke_height.metres()
        spy_r = pt.spy_diameter.metres() / 2
        if spy_r <= 0:
            raise ValueError("side-wall spyhole diameter must be positive")

        width = ch.width.metres()
        flue_h = p.flue_height.metres()
        wall_btw = kiln.chimney.wall_between.metres()
        for i in range(n):
            if crowns[i] <= springings[i]:
                raise ValueError(f"chamber {i + 1} crown must exceed its springing")
            if side_drops[i] < 0 or side_drops[i] >= (crowns[i] - springings[i]) - 0.05:
                raise ValueError(f"chamber {i + 1} side_drop leaves insufficient side arch rise")
            if not 0.25 <= peak_shares[i] <= 0.75:
                raise ValueError(f"chamber {i + 1} peak_share {peak_shares[i]} out of [0.25, 0.75]")
            if i > 0 and floors[i] < floors[i - 1]:
                raise ValueError(f"chamber {i + 1} floor must not drop below chamber {i}")
            if flue_counts[i] * flue_widths[i] >= width - 0.1:
                raise ValueError(f"partition {i + 1} flues leave no pier brickwork")
            if i > 0 and floors[i] + flue_h >= floors[i - 1] + springings[i - 1]:
                raise ValueError(
                    f"partition {i}–{i + 1} transfer flues reach above lower springing"
                )
            if door_off < 0 or door_off + door_w > lengths[i]:
                raise ValueError(f"door extends past chamber {i + 1} length")
            side_arch_i = AsymmetricArch(
                lengths[i],
                floors[i] + springings[i],
                (crowns[i] - springings[i]) - side_drops[i],
                lengths[i] * peak_shares[i],
            )
            u_seg_lo = -(p.front_thickness.metres() if i == 0 else p_thick[i - 1] / 2)
            u_seg_hi = lengths[i] + (wall_btw if i == n - 1 else p_thick[i] / 2)
            bearing = min(kiln.brick.length.metres() * 0.4, max(0.05, door_off - u_seg_lo - 0.02))
            if door_head == "arch":
                r_out_door = door_w / 2 + door_arch
                u_mid = door_off + door_w / 2
                z_cen = floors[i] + door_h - door_w / 2
                for k in range(17):
                    ang = math.pi * k / 16
                    u_pt = u_mid - r_out_door * math.cos(ang)
                    z_pt = z_cen + r_out_door * math.sin(ang)
                    z_cap = (
                        side_arch_i.inside(u_pt)
                        if 0.0 <= u_pt <= lengths[i]
                        else floors[i] + springings[i] + ch.arch_thickness.metres()
                    )
                    if u_pt < u_seg_lo + 0.01 or u_pt > u_seg_hi - 0.01 or z_pt > z_cap - 0.01:
                        raise ValueError(f"door arch ring exceeds chamber {i + 1} envelope")
            else:
                z_cap_head = floors[i] + door_h + door_arch
                for u_pt in (door_off - bearing, door_off + door_w + bearing):
                    z_cap = (
                        side_arch_i.inside(u_pt)
                        if 0.0 <= u_pt <= lengths[i]
                        else floors[i] + springings[i] + ch.arch_thickness.metres()
                    )
                    if (
                        u_pt < u_seg_lo + 0.01
                        or u_pt > u_seg_hi - 0.01
                        or z_cap_head > z_cap - 0.01
                    ):
                        raise ValueError(f"door lintel exceeds chamber {i + 1} envelope")
            if stoke_host == "wall":
                if (
                    st_off < st_r + 0.02
                    or st_off > lengths[i] - st_r - 0.02
                    or st_h < st_r + 0.02
                    or st_h > (side_arch_i.inside(st_off) - floors[i]) - st_r - 0.02
                ):
                    raise ValueError(f"side stoke port outside chamber {i + 1} side wall")
                if door_side == "both" and not (
                    st_off - st_r >= door_off + door_w + 0.02 or st_off + st_r <= door_off - 0.02
                ):
                    raise ValueError("side stoke port overlaps doorway when doors.side is 'both'")
            elif (
                st_r <= 0
                or 2 * st_r > door_w - 0.04
                or st_h < st_r + 0.02
                or st_h > door_h - st_r - 0.04
            ):
                raise ValueError("door stoke port outside door bricking")
            if vap_cnt > 0 and not 0.55 <= vapour_shares[i] <= 0.9:
                raise ValueError(
                    f"chamber {i + 1} vapour_share {vapour_shares[i]} must sit on back flank"
                )
            u_spy = lengths[i] * spy_shares[i]
            z_spy_c = floors[i] + spy_sills[i] + spy_r
            for k in range(16):
                ang = 2.0 * math.pi * k / 16
                u_pt = u_spy + spy_r * math.cos(ang)
                z_pt = z_spy_c + spy_r * math.sin(ang)
                if (
                    u_pt < 0.01
                    or u_pt > lengths[i] - 0.01
                    or z_pt < floors[i] + 0.01
                    or z_pt > side_arch_i.inside(u_pt) - 0.01
                ):
                    raise ValueError(f"side-wall spyhole outside chamber {i + 1} upper side wall")
            if door_head == "arch":
                r_out_door = door_w / 2 + door_arch
                u_mid = door_off + door_w / 2
                z_cen = floors[i] + door_h - door_w / 2
                if z_spy_c >= z_cen:
                    clear_door = (
                        math.hypot(u_spy - u_mid, z_spy_c - z_cen) >= r_out_door + spy_r + 0.01
                    )
                else:
                    clear_door = (
                        u_spy - spy_r >= door_off + door_w + 0.01
                        or u_spy + spy_r <= door_off - 0.01
                    )
            else:
                clear_door = (
                    u_spy - spy_r >= door_off + door_w + bearing + 0.01
                    or u_spy + spy_r <= door_off - bearing - 0.01
                    or floors[i] + spy_sills[i] >= floors[i] + door_h + door_arch + 0.01
                )
            if not clear_door:
                raise ValueError(f"side-wall spyhole overlaps chamber {i + 1} doorway")
            if (
                stoke_host == "wall"
                and door_side == "both"
                and math.hypot(u_spy - st_off, (spy_sills[i] + spy_r) - st_h) < st_r + spy_r + 0.02
            ):
                raise ValueError(f"side-wall spyhole overlaps chamber {i + 1} stoke port")
        inlet_top = floors[0] + flue_h
        if fb.crown.metres() <= inlet_top:
            raise ValueError("firebox crown must rise above chamber 1 inlet flues")
        ratio_z = (inlet_top - fb.springing.metres()) / (fb.crown.metres() - fb.springing.metres())
        fb_flue_half = min(
            width / 2,
            max(0.0, (width / 2) * math.sqrt(max(0.0, 1.0 - ratio_z**2)) - 0.015),
        )
        if 2 * fb_flue_half - flue_counts[0] * flue_widths[0] < 0.05:
            raise ValueError("partition 1 flues do not fit under enclosed firebox dome")

        cm = kiln.chimney
        c_flues = cm.flues.count()
        c_web = cm.web_thickness.metres()
        if c_flues * c_web >= width:
            raise ValueError("chimney webs exceed chamber inside width")

        # Longitudinal station coordinates (y from outer brick nose 0)
        part_y0: list[float] = [fb_len]
        part_y1: list[float] = [fb_len + p.front_thickness.metres()]
        ch_y0: list[float] = []
        ch_y1: list[float] = []
        cursor = part_y1[0]
        for i in range(n):
            ch_y0.append(cursor)
            ch_y1.append(cursor + lengths[i])
            cursor = ch_y1[-1]
            if i < n - 1:
                part_y0.append(cursor)
                part_y1.append(cursor + p_thick[i])
                cursor = part_y1[-1]
        # Exit partition wall-n-c
        wall_btw = cm.wall_between.metres()
        part_y0.append(cursor)
        part_y1.append(cursor + wall_btw)
        chm_y0 = cursor + wall_btw
        chm_y1 = chm_y0 + cm.flue_depth.metres()
        brick_len = chm_y1 + cm.back_wall_thickness.metres()

        ov = kiln.overcoat.thickness.metres()
        chm_base = floors[-1] + cm.back_block.metres()
        chm_top = chm_base + cm.back_wall_height.metres() + cm.outlet_height.metres()
        side = ch.wall_side.metres()
        outer_w = width + 2 * side

        b_len = kiln.brick.length.metres()
        b_wid = kiln.brick.width.metres()
        b_thk = kiln.brick.thickness.metres()
        shape = laid.Shape("vernacular brick", b_len, b_wid, b_thk)

        return cls(
            brick_length=b_len,
            brick_width=b_wid,
            brick_thickness=b_thk,
            brick_shape=shape,
            fb_length=fb_len,
            fb_front_wall=fb_front,
            fb_inside_length=fb_in,
            air_width=fb.air_width.metres(),
            air_height=fb.air_height.metres(),
            lintel=fb.lintel.metres(),
            stoke_width=fb.stoke_width.metres(),
            stoke_height=fb.stoke_height.metres(),
            pit_length=pit_len,
            pit_depth=fb.pit_depth.metres(),
            retaining_wall=ret_w,
            fb_springing=fb.springing.metres(),
            fb_crown=fb.crown.metres(),
            fb_arch=fb.arch_thickness.metres(),
            grate_width=fb.grate_width.metres(),
            grate_depth=fb.grate_depth.metres(),
            grate_bars_each_side=fb.grate_bars_each_side.count(),
            grate_strip=fb.grate_strip.metres(),
            fb_side_stoke=fb_side_stoke,
            n_chambers=n,
            width=width,
            lengths=lengths,
            floors=floors,
            springings=springings,
            crowns=crowns,
            side_drops=side_drops,
            peak_shares=peak_shares,
            arch_thickness=ch.arch_thickness.metres(),
            wall_side=side,
            floor_thickness=ch.floor_thickness.metres(),
            front_partition=p.front_thickness.metres(),
            partition_thicknesses=p_thick,
            flue_counts=flue_counts,
            flue_widths=flue_widths,
            flue_height=flue_h,
            diffuser_piers=p.diffuser_piers.count(),
            diffuser_projection=p.diffuser_projection.metres(),
            door_side=door_side,
            door_head=door_head,
            door_width=door_w,
            door_height=door_h,
            door_offset=door_off,
            door_brick=kiln.doors.brick_thickness.metres(),
            door_arch=door_arch,
            vapour_per_chamber=vap_cnt,
            vapour_diameter=pt.vapour_diameter.metres(),
            vapour_shares=vapour_shares,
            spy_diameter=pt.spy_diameter.metres(),
            spy_sills=spy_sills,
            spy_shares=spy_shares,
            stoke_host=stoke_host,
            side_stoke_diameter=pt.stoke_diameter.metres(),
            side_stoke_height=pt.stoke_height.metres(),
            side_stoke_offset=pt.stoke_offset.metres(),
            cone_peeps_per_door=pt.cone_peeps_per_door.count(),
            cone_peep_diameter=pt.cone_peep_diameter.metres(),
            cone_peep_heights=cone_heights,
            back_block=cm.back_block.metres(),
            wall_between=wall_btw,
            chimney_flue_depth=cm.flue_depth.metres(),
            chimney_flues=c_flues,
            chimney_web=c_web,
            chimney_back_height=cm.back_wall_height.metres(),
            chimney_back_wall=cm.back_wall_thickness.metres(),
            chimney_outlet=cm.outlet_height.metres(),
            chimney_cap=cm.cap_thickness.metres(),
            overcoat=ov,
            shelf_length=kiln.setting.shelf_length.metres(),
            shelf_width=kiln.setting.shelf_width.metres(),
            shelf_thickness=kiln.setting.shelf_thickness.metres(),
            setting_tiers=kiln.setting.tiers.count(),
            post_size=kiln.setting.post_size.metres(),
            layer_clear=kiln.setting.layer_clear.metres(),
            end_clear=kiln.setting.end_clear.metres(),
            side_clear=kiln.setting.side_clear.metres(),
            angle_name=kiln.frame.angle.text(),
            buckstays_per_side=kiln.frame.buckstays_per_side.count(),
            chamber_y0=tuple(ch_y0),
            chamber_y1=tuple(ch_y1),
            partition_y0=tuple(part_y0),
            partition_y1=tuple(part_y1),
            chimney_y0=chm_y0,
            chimney_y1=chm_y1,
            chimney_base_z=chm_base,
            chimney_top_z=chm_top,
            brick_length_total=brick_len,
            overall_length=brick_len + 2 * ov,
            outer_width=outer_w,
            overall_width=outer_w + 2 * ov,
        )

    def chamber_arch_at(self, i: int, x: float = 0.0) -> AsymmetricArch:
        """Asymmetric vault intrados at transverse coordinate ``x`` (drop toward side walls)."""
        drop = _piecewise_drop(x, self.width / 2, self.side_drops[i])
        return AsymmetricArch(
            self.lengths[i],
            self.floors[i] + self.springings[i],
            (self.crowns[i] - self.springings[i]) - drop,
            self.lengths[i] * self.peak_shares[i],
        )

    @property
    def chamber_arches(self) -> tuple[AsymmetricArch, ...]:
        """Centerline offset-crown tatami inside curve for each chamber (local u along length)."""
        return tuple(self.chamber_arch_at(i, 0.0) for i in range(self.n_chambers))

    @property
    def chamber_volumes(self) -> tuple[float, ...]:
        """Empty volume of each chamber (m³), exact integral over transverse side_drop."""
        return tuple(
            self.width
            * (
                self.lengths[i] * self.springings[i]
                + math.pi
                * self.lengths[i]
                * ((self.crowns[i] - self.springings[i]) - self.side_drops[i] / 3.0)
                / 4.0
            )
            for i in range(self.n_chambers)
        )

    @property
    def total_chamber_volume(self) -> float:
        return sum(self.chamber_volumes)

    @property
    def chimney_flue_width(self) -> float:
        return (self.width - (self.chimney_flues - 1) * self.chimney_web) / self.chimney_flues

    @property
    def chimney_flue_area(self) -> float:
        """Combined vertical area across all rear chimney channels (m²)."""
        return self.chimney_flues * self.chimney_flue_width * self.chimney_flue_depth

    @property
    def inlet_area(self) -> float:
        return self.flue_counts[0] * self.flue_widths[0] * self.flue_height

    @property
    def exit_area(self) -> float:
        return self.flue_counts[-1] * self.flue_widths[-1] * self.flue_height

    @property
    def flue_centers(self) -> tuple[tuple[float, ...], ...]:
        """Local x centers of flues in each partition (from chamber left -W/2 to right +W/2)."""
        half = self.width / 2
        out: list[tuple[float, ...]] = []
        for idx, (count, fw) in enumerate(zip(self.flue_counts, self.flue_widths, strict=True)):
            if idx == 0:
                inlet_top = self.floors[0] + self.flue_height
                ratio_z = (inlet_top - self.fb_springing) / (self.fb_crown - self.fb_springing)
                span_half = min(
                    half,
                    max(0.0, half * math.sqrt(max(0.0, 1.0 - ratio_z**2)) - 0.015),
                )
                if count == 1:
                    out.append((0.0,))
                else:
                    pier = (2 * span_half - count * fw) / (count - 1)
                    out.append(tuple(-span_half + fw / 2 + j * (fw + pier) for j in range(count)))
            elif idx == self.n_chambers:  # align exit flues with chimney channels across webs
                step = fw + self.chimney_web
                out.append(tuple(-half + fw / 2 + j * step for j in range(count)))
            else:
                # End flues close to side walls; middle flues evenly spaced by piers
                pier = (self.width - count * fw) / (count - 1)
                out.append(tuple(-half + fw / 2 + j * (fw + pier) for j in range(count)))
        return tuple(out)

    @property
    def door_signs(self) -> tuple[float, ...]:
        """Wall normal signs (-1 left, +1 right) carrying round-headed chamber doors."""
        if self.door_side == "both":
            return (-1.0, 1.0)
        return (-1.0,) if self.door_side == "left" else (1.0,)

    @property
    def stoke_signs(self) -> tuple[float, ...]:
        """Wall normal signs (-1 left, +1 right) carrying chamber or door stoke holes."""
        if self.stoke_host == "door" or self.door_side == "both":
            return self.door_signs
        return (1.0,) if self.door_side == "left" else (-1.0,)

    @property
    def door_count(self) -> int:
        return self.n_chambers * len(self.door_signs)

    @property
    def stoke_port_count(self) -> int:
        return self.n_chambers * len(self.stoke_signs)

    @property
    def spy_signs(self) -> tuple[float, ...]:
        """Wall normal signs (-1 left, +1 right) carrying high side-wall spyholes."""
        return self.door_signs

    @property
    def spy_port_count(self) -> int:
        return self.n_chambers * len(self.spy_signs)

    @property
    def vapour_port_count(self) -> int:
        return self.n_chambers * self.vapour_per_chamber

    @property
    def vapour_x_centers(self) -> tuple[float, ...]:
        """Transverse interior x positions of the row of vault vapour ports across chamber."""
        if self.vapour_per_chamber <= 0:
            return ()
        half = self.width / 2
        step = self.width / (self.vapour_per_chamber + 1)
        return tuple(-half + (i + 1) * step for i in range(self.vapour_per_chamber))


def _cut_part(part: KilnPart, cutter: bd.Part) -> list[KilnPart]:
    """Subtract ``cutter`` when bounding boxes overlap and return non-sliver solid pieces."""
    pa, pb = part.solid.bounding_box(), cutter.bounding_box()
    if any(
        getattr(pa.max, ax) <= getattr(pb.min, ax) + 1e-4
        or getattr(pb.max, ax) <= getattr(pa.min, ax) + 1e-4
        for ax in ("X", "Y", "Z")
    ):
        return [part]
    diff = part.solid - cutter
    solids = diff.solids()
    if len(solids) == 1 and isinstance(diff, bd.Part) and diff.volume / MM**3 > MIN_PIECE_M3:
        return [KilnPart(part.name, part.kind, part.material, diff)]
    out: list[KilnPart] = []
    for idx, solid_piece in enumerate(solids, start=1):
        if solid_piece.volume / MM**3 <= MIN_PIECE_M3:
            continue
        suffix = "" if len(solids) == 1 else f" ({idx})"
        body = bd.Part() + solid_piece
        assert isinstance(body, bd.Part)
        out.append(KilnPart(f"{part.name}{suffix}", part.kind, part.material, body))
    return out


def _intersect_part(part: KilnPart, mask: bd.Part) -> list[KilnPart]:
    """Intersect ``part`` with ``mask`` safely, skipping disjoint or sliver results."""
    pa, pb = part.solid.bounding_box(), mask.bounding_box()
    if any(
        getattr(pa.max, ax) <= getattr(pb.min, ax) + 1e-4
        or getattr(pb.max, ax) <= getattr(pa.min, ax) + 1e-4
        for ax in ("X", "Y", "Z")
    ):
        return []
    inter = part.solid & mask
    solids = inter.solids()
    if len(solids) == 1 and isinstance(inter, bd.Part) and inter.volume / MM**3 > MIN_PIECE_M3:
        return [KilnPart(part.name, part.kind, part.material, inter)]
    out: list[KilnPart] = []
    for idx, solid_piece in enumerate(solids, start=1):
        if solid_piece.volume / MM**3 <= MIN_PIECE_M3:
            continue
        suffix = "" if len(solids) == 1 else f" ({idx})"
        body = bd.Part() + solid_piece
        assert isinstance(body, bd.Part)
        out.append(KilnPart(f"{part.name}{suffix}", part.kind, part.material, body))
    return out


def _cut_many(parts: list[KilnPart], cutters: list[bd.Part]) -> list[KilnPart]:
    current = parts
    for cutter in cutters:
        next_parts: list[KilnPart] = []
        for p in current:
            next_parts.extend(_cut_part(p, cutter))
        current = next_parts
    return current


def _dplan_prism(r: float, cy: float, y_back: float, z0: float, height: float) -> bd.Part:
    """Exact analytical D-plan prism: semicircular front of radius ``r`` centered at (0, cy)."""
    y_top = max(y_back, cy + 0.05)
    arc = bd.ThreePointArc((-r * MM, cy * MM), (0.0, (cy - r) * MM), (r * MM, cy * MM))
    left = bd.Line((-r * MM, y_top * MM), (-r * MM, cy * MM))
    right = bd.Line((r * MM, cy * MM), (r * MM, y_top * MM))
    back = bd.Line((r * MM, y_top * MM), (-r * MM, y_top * MM))
    face = bd.make_face(bd.Wire([left, arc, right, back]))
    ext = bd.Pos(0.0, 0.0, z0 * MM) * bd.extrude(face, amount=height * MM)
    assert isinstance(ext, bd.Part)
    if y_back < y_top - 1e-6:
        return common(ext, box((-r - 0.1, -0.5, z0 - 0.1), (r + 0.1, y_back, z0 + height + 0.1)))
    return ext


def _piecewise_drop(x: float, half: float, side_drop: float, half_panels: int = 4) -> float:
    """Piecewise-linear parabolic side drop across ``half_panels`` half-span knots."""
    if half <= 1e-9 or side_drop <= 0.0:
        return 0.0
    ax = min(half, abs(x))
    u = ax / half * half_panels
    idx = min(half_panels - 1, int(u))
    t = u - idx
    d0 = side_drop * ((idx / half_panels) ** 2)
    d1 = side_drop * (((idx + 1) / half_panels) ** 2)
    return d0 + t * (d1 - d0)


def _side_domed_ring_pts(
    c_arch: AsymmetricArch,
    y0: float,
    half: float,
    side_drop: float,
    x: float,
    theta0: float,
    theta1: float,
    off0: float,
    off1: float,
    steps: int,
) -> list[tuple[float, float]]:
    """Closed (y, z) arch slice points at transverse coordinate ``x`` with parabolic side drop."""
    drop = _piecewise_drop(x, half, side_drop)
    thetas = [theta0 + (theta1 - theta0) * k / steps for k in range(steps + 1)]
    inner: list[tuple[float, float]] = []
    outer: list[tuple[float, float]] = []
    for theta in thetas:
        u0, zc0, (nu_c, nz_c) = c_arch.point_and_normal(theta, 0.0)
        sin_f = (zc0 - c_arch.springing) / c_arch.rise if c_arch.rise > 1e-6 else 0.0
        z_in = c_arch.springing + (c_arch.rise - drop) * sin_f
        inner.append((y0 + u0 + off0 * nu_c, z_in + off0 * nz_c))
        outer.append((y0 + u0 + off1 * nu_c, z_in + off1 * nz_c))
    return inner + list(reversed(outer))


def _side_domed_ring_loft(
    c_arch: AsymmetricArch,
    y0: float,
    half: float,
    side_drop: float,
    xs: Sequence[float],
    theta0: float,
    theta1: float,
    off0: float,
    off1: float,
    steps: int,
) -> bd.Part:
    """Loft a side-domed tatami vault ring slice smoothly across ``xs``."""
    faces: list[bd.Face] = []
    for x in xs:
        pts = _side_domed_ring_pts(
            c_arch, y0, half, side_drop, x, theta0, theta1, off0, off1, steps
        )
        face_2d = bd.make_face(bd.Polyline(*[(y * MM, z * MM) for y, z in pts], close=True))
        plane = bd.Plane(origin=(x * MM, 0.0, 0.0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
        faces.extend((plane * face_2d).faces())
    lofted = bd.loft(faces, ruled=True)
    assert isinstance(lofted, bd.Part)
    return lofted


def _dplan_dome_shell(
    r0: float,
    h0: float,
    r1: float,
    h1: float,
    cy: float,
    y_back: float,
    z_spring: float,
) -> bd.Part:
    """Enclosed elliptical half-dome (front y <= cy) plus matching arch collar to ``y_back``."""
    inner_q = bd.EllipticalCenterArc((0.0, 0.0), r0 * MM, h0 * MM, start_angle=0.0, arc_size=90.0)
    top_seg = bd.Line((0.0, h0 * MM), (0.0, h1 * MM))
    outer_q = bd.EllipticalCenterArc((0.0, 0.0), r1 * MM, h1 * MM, start_angle=0.0, arc_size=90.0)
    base_seg = bd.Line((r1 * MM, 0.0), (r0 * MM, 0.0))
    meridian_2d = bd.make_face(bd.Wire([inner_q, top_seg, outer_q.reversed(), base_seg]))
    meridian_plane = bd.Plane(
        origin=(0.0, cy * MM, z_spring * MM), x_dir=(1, 0, 0), z_dir=(0, -1, 0)
    )
    meridian = meridian_plane * meridian_2d
    half_dome = bd.revolve(
        meridian.faces(),
        axis=bd.Axis((0.0, cy * MM, 0.0), (0.0, 0.0, -1.0)),
        revolution_arc=180.0,
    )
    assert isinstance(half_dome, bd.Part)
    if y_back <= cy + 1e-6:
        clip = box(
            (-r1 - 0.1, cy - r1 - 0.1, z_spring - 0.1),
            (r1 + 0.1, y_back, z_spring + h1 + 0.1),
        )
        return common(half_dome, clip)
    inner_a = bd.EllipticalCenterArc((0.0, 0.0), r0 * MM, h0 * MM, start_angle=0.0, arc_size=180.0)
    left_base = bd.Line((-r0 * MM, 0.0), (-r1 * MM, 0.0))
    outer_a = bd.EllipticalCenterArc((0.0, 0.0), r1 * MM, h1 * MM, start_angle=0.0, arc_size=180.0)
    right_base = bd.Line((r1 * MM, 0.0), (r0 * MM, 0.0))
    ring_face = bd.make_face(bd.Wire([inner_a, left_base, outer_a.reversed(), right_base]))
    collar = (
        bd.Pos(0.0, y_back * MM, z_spring * MM)
        * bd.Rot(90, 0, 0)
        * bd.extrude(ring_face, amount=(y_back - cy) * MM)
    )
    combined = half_dome + collar
    assert isinstance(combined, bd.Part)
    return combined


def _hillside(g: ClimbingGeometry, mat: str) -> list[KilnPart]:
    """Stepped hillside foundation pad, firebox sloped ground mound, and chamber plinths."""
    half_out = g.outer_width / 2
    ground_z = -0.1524  # 6 in earth footing slab below ash pit
    ft = g.floor_thickness
    ret_back = g.fb_front_wall + g.pit_length + g.retaining_wall
    slope_top_z = g.floors[0] - ft
    parts = [
        KilnPart(
            "hillside footing pad",
            HILL_KIND,
            HILL_MAT,
            box((-half_out, 0.0, ground_z), (half_out, g.brick_length_total, 0.0)),
        ),
        KilnPart(
            "firebox shaped ground",
            HILL_KIND,
            HILL_MAT,
            along_profile(
                [
                    (ret_back, 0.0),
                    (g.partition_y0[0], 0.0),
                    (g.partition_y0[0], g.floors[0]),
                    (ret_back, g.pit_depth),
                ],
                -g.width / 2,
                g.width / 2,
            ),
        ),
    ]
    # Sub-plinths under side walls of firebox and each chamber/partition up to stepped floors
    parts.extend(
        [
            KilnPart(
                "wall-fb-1 center footing",
                WALL_KIND,
                mat,
                box(
                    (-g.width / 2, g.partition_y0[0], 0.0),
                    (g.width / 2, g.partition_y1[0], g.floors[0]),
                ),
            ),
            KilnPart(
                "wall-fb-1 side footing L",
                WALL_KIND,
                mat,
                box(
                    (-half_out, g.partition_y0[0], 0.0),
                    (-g.width / 2, g.partition_y1[0], slope_top_z),
                ),
            ),
            KilnPart(
                "wall-fb-1 side footing R",
                WALL_KIND,
                mat,
                box(
                    (g.width / 2, g.partition_y0[0], 0.0),
                    (half_out, g.partition_y1[0], slope_top_z),
                ),
            ),
        ]
    )
    # Chamber floors and underlying stepped earth/hillside plinths
    for i in range(g.n_chambers):
        fl_z = g.floors[i]
        y0, y1 = g.chamber_y0[i], g.chamber_y1[i]
        parts.append(
            KilnPart(
                f"hillside terrace {i + 1}",
                HILL_KIND,
                HILL_MAT,
                box((-half_out, y0, 0.0), (half_out, y1, fl_z - ft)),
            )
        )
        parts.append(
            KilnPart(
                f"chamber-{i + 1} floor",
                FLOOR_KIND,
                mat,
                box((-g.width / 2, y0, fl_z - ft), (g.width / 2, y1, fl_z)),
            )
        )
        if i < g.n_chambers - 1:
            next_fl = g.floors[i + 1]
            y_p0, y_p1 = g.partition_y0[i + 1], g.partition_y1[i + 1]
            y_mid = (y_p0 + y_p1) / 2
            parts.append(
                KilnPart(
                    f"partition-{i + 1}-{i + 2} center footing",
                    HILL_KIND,
                    HILL_MAT,
                    box((-g.width / 2, y_p0, 0.0), (g.width / 2, y_p1, next_fl)),
                )
            )
            for sign, s_lbl in ((-1, "L"), (1, "R")):
                x0 = -half_out if sign < 0 else g.width / 2
                x1 = -g.width / 2 if sign < 0 else half_out
                parts.append(
                    KilnPart(
                        f"partition-{i + 1}-{i + 2} side footing front {s_lbl}",
                        HILL_KIND,
                        HILL_MAT,
                        box((x0, y_p0, 0.0), (x1, y_mid, fl_z - ft)),
                    )
                )
                parts.append(
                    KilnPart(
                        f"partition-{i + 1}-{i + 2} side footing back {s_lbl}",
                        HILL_KIND,
                        HILL_MAT,
                        box((x0, y_mid, 0.0), (x1, y_p1, next_fl - ft)),
                    )
                )
    # Rear exit partition footing + chimney rear plinth (firebox D-plan curves clear shoulders)
    ch_base = g.chimney_base_z
    ch_last_fl_bot = g.floors[-1] - g.floor_thickness
    last_w = f"wall-{g.n_chambers}-c"
    parts.extend(
        [
            KilnPart(
                f"{last_w} center footing",
                HILL_KIND,
                HILL_MAT,
                box(
                    (-g.width / 2, g.partition_y0[-1], 0.0),
                    (g.width / 2, g.partition_y1[-1], g.floors[-1]),
                ),
            ),
            KilnPart(
                f"{last_w} side footing L",
                HILL_KIND,
                HILL_MAT,
                box(
                    (-half_out, g.partition_y0[-1], 0.0),
                    (-g.width / 2, g.partition_y1[-1], ch_last_fl_bot),
                ),
            ),
            KilnPart(
                f"{last_w} side footing R",
                HILL_KIND,
                HILL_MAT,
                box(
                    (g.width / 2, g.partition_y0[-1], 0.0),
                    (half_out, g.partition_y1[-1], ch_last_fl_bot),
                ),
            ),
            KilnPart(
                "chimney base plinth",
                HILL_KIND,
                HILL_MAT,
                box(
                    (-g.width / 2, g.chimney_y0, 0.0), (g.width / 2, g.brick_length_total, ch_base)
                ),
            ),
            KilnPart(
                "chimney side footing L",
                HILL_KIND,
                HILL_MAT,
                box(
                    (-half_out, g.chimney_y0, 0.0),
                    (-g.width / 2, g.brick_length_total, ch_last_fl_bot),
                ),
            ),
            KilnPart(
                "chimney side footing R",
                HILL_KIND,
                HILL_MAT,
                box(
                    (g.width / 2, g.chimney_y0, 0.0),
                    (half_out, g.brick_length_total, ch_last_fl_bot),
                ),
            ),
        ]
    )
    # Trim firebox shaped ground to analytical inner D-plan cylinder so there is zero overlap
    r_in = g.width / 2
    cy = r_in + g.fb_front_wall
    fb_interior = _dplan_prism(r_in, cy, g.fb_length, -0.05, g.floors[0] + 0.1)
    parts[1] = KilnPart(
        "firebox shaped ground", HILL_KIND, HILL_MAT, common(parts[1].solid, fb_interior)
    )
    return parts


def _dplan_dome_bricks(
    g: ClimbingGeometry,
    r_in: float,
    r_out: float,
    cy: float,
    mat: str,
) -> list[KilnPart]:
    """Enclosed D-plan tatami firebox dome laid in staggered revolved wedge brick rings."""
    rise = g.fb_crown - g.fb_springing
    h0, h1 = rise, rise + g.fb_arch
    arc_quarter = 0.5 * math.pi * (0.5 * (r_in + h0))
    n_rings = max(4, round(arc_quarter / g.brick_thickness))
    meridian_plane = bd.Plane(
        origin=(0.0, cy * MM, g.fb_springing * MM), x_dir=(1, 0, 0), z_dir=(0, -1, 0)
    )
    rev_axis = bd.Axis((0.0, cy * MM, 0.0), (0.0, 0.0, -1.0))
    clip_len = (
        box(
            (-r_out - 0.1, cy - r_out - 0.1, g.fb_springing - 0.1),
            (r_out + 0.1, g.fb_length, g.fb_springing + h1 + 0.1),
        )
        if g.fb_length < cy - 1e-6
        else None
    )
    parts: list[KilnPart] = []
    for m in range(n_rings):
        phi0 = 90.0 * m / n_rings
        phi1 = 90.0 * (m + 1) / n_rings
        p_in0 = (r_in * math.cos(math.radians(phi0)), h0 * math.sin(math.radians(phi0)))
        p_in1 = (r_in * math.cos(math.radians(phi1)), h0 * math.sin(math.radians(phi1)))
        p_out0 = (r_out * math.cos(math.radians(phi0)), h1 * math.sin(math.radians(phi0)))
        p_out1 = (r_out * math.cos(math.radians(phi1)), h1 * math.sin(math.radians(phi1)))
        arc_in = bd.EllipticalCenterArc(
            (0.0, 0.0), r_in * MM, h0 * MM, start_angle=phi0, arc_size=phi1 - phi0
        )
        top_seg = bd.Line((p_in1[0] * MM, p_in1[1] * MM), (p_out1[0] * MM, p_out1[1] * MM))
        arc_out = bd.EllipticalCenterArc(
            (0.0, 0.0), r_out * MM, h1 * MM, start_angle=phi0, arc_size=phi1 - phi0
        )
        bot_seg = bd.Line((p_out0[0] * MM, p_out0[1] * MM), (p_in0[0] * MM, p_in0[1] * MM))
        meridian = meridian_plane * bd.make_face(
            bd.Wire([arc_in, top_seg, arc_out.reversed(), bot_seg])
        )
        r_ring = 0.5 * (r_in + r_out) * math.cos(math.radians(0.5 * (phi0 + phi1)))
        n_az = max(4, round(math.pi * max(r_ring, 0.14) / g.brick_width))
        d_az = 180.0 / n_az
        if m % 2 == 0:
            spans = [(k * d_az, (k + 1) * d_az) for k in range(n_az)]
        else:
            spans = [
                (0.0, 0.5 * d_az),
                *((0.5 * d_az + k * d_az, 1.5 * d_az + k * d_az) for k in range(n_az - 1)),
                (180.0 - 0.5 * d_az, 180.0),
            ]
        for k_idx, (az0, az1) in enumerate(spans, start=1):
            wedge_raw = bd.revolve(meridian.faces(), axis=rev_axis, revolution_arc=az1 - az0)
            assert isinstance(wedge_raw, bd.Part)
            wedge = (
                bd.Pos(0.0, cy * MM, 0.0)
                * bd.Rot(0.0, 0.0, -az0)
                * bd.Pos(0.0, -cy * MM, 0.0)
                * wedge_raw
            )
            assert isinstance(wedge, bd.Part)
            wedge_part = KilnPart(f"firebox dome brick {m + 1}.{k_idx}", ARCH_KIND, mat, wedge)
            if clip_len is not None:
                parts.extend(_intersect_part(wedge_part, clip_len))
            elif wedge.volume / MM**3 > MIN_PIECE_M3:
                parts.append(wedge_part)
        if g.fb_length > cy + 1e-4:
            # Collar arch bricks along straight tangent between cy and g.fb_length (both flanks)
            for side_tag, s_sign in (("L", -1.0), ("R", 1.0)):
                ring_xz = [
                    (
                        s_sign * r_in * math.cos(math.radians(phi0)),
                        g.fb_springing + h0 * math.sin(math.radians(phi0)),
                    ),
                    (
                        s_sign * r_in * math.cos(math.radians(phi1)),
                        g.fb_springing + h0 * math.sin(math.radians(phi1)),
                    ),
                    (
                        s_sign * r_out * math.cos(math.radians(phi1)),
                        g.fb_springing + h1 * math.sin(math.radians(phi1)),
                    ),
                    (
                        s_sign * r_out * math.cos(math.radians(phi0)),
                        g.fb_springing + h1 * math.sin(math.radians(phi0)),
                    ),
                ]
                if s_sign < 0:
                    ring_xz = list(reversed(ring_xz))
                y_cur = cy
                step = g.brick_length / 2 if m % 2 else g.brick_length
                c_idx = 0
                while g.fb_length - y_cur > 1e-5:
                    c_idx += 1
                    y_next = min(g.fb_length, y_cur + step)
                    cb = profile(ring_xz, y_cur, y_next)
                    if cb.volume / MM**3 > MIN_PIECE_M3:
                        parts.append(
                            KilnPart(
                                f"firebox dome collar {side_tag}{m + 1}.{c_idx}", ARCH_KIND, mat, cb
                            )
                        )
                    y_cur = y_next
                    step = g.brick_length
    return parts


def _firebox_wall_bricks(
    g: ClimbingGeometry,
    r_in: float,
    r_out: float,
    cy: float,
    mat: str,
) -> list[KilnPart]:
    """Coursed radial-header brickwork around the D-plan firebox (Olsen Figs. 4-42, 4-43, 8-6)."""
    r_mid = 0.5 * (r_in + r_out)
    n_arc = max(8, round(math.pi * r_mid / g.brick_width))
    d_deg = 180.0 / n_arc
    n_courses = math.ceil(g.fb_springing / g.brick_thickness)
    parts: list[KilnPart] = []
    for c in range(n_courses):
        z0 = c * g.brick_thickness
        z1 = min(g.fb_springing, (c + 1) * g.brick_thickness)
        if z1 - z0 <= 1e-5:
            continue
        if c % 2 == 0:
            spans = [(180.0 + k * d_deg, 180.0 + (k + 1) * d_deg) for k in range(n_arc)]
        else:
            spans = [
                (180.0, 180.0 + 0.5 * d_deg),
                *((180.0 + (k + 0.5) * d_deg, 180.0 + (k + 1.5) * d_deg) for k in range(n_arc - 1)),
                (360.0 - 0.5 * d_deg, 360.0),
            ]
        clip_y = (
            box((-r_out - 0.1, -0.5, z0 - 0.01), (r_out + 0.1, g.fb_length, z1 + 0.01))
            if g.fb_length < cy - 1e-6
            else None
        )
        for k_idx, (deg0, deg1) in enumerate(spans, start=1):
            p_in0 = (
                r_in * math.cos(math.radians(deg0)),
                cy + r_in * math.sin(math.radians(deg0)),
            )
            p_in1 = (
                r_in * math.cos(math.radians(deg1)),
                cy + r_in * math.sin(math.radians(deg1)),
            )
            p_out0 = (
                r_out * math.cos(math.radians(deg0)),
                cy + r_out * math.sin(math.radians(deg0)),
            )
            p_out1 = (
                r_out * math.cos(math.radians(deg1)),
                cy + r_out * math.sin(math.radians(deg1)),
            )
            in_arc = bd.CenterArc((0.0, cy * MM), r_in * MM, start_angle=deg0, arc_size=deg1 - deg0)
            end1 = bd.Line((p_in1[0] * MM, p_in1[1] * MM), (p_out1[0] * MM, p_out1[1] * MM))
            out_arc = bd.CenterArc(
                (0.0, cy * MM), r_out * MM, start_angle=deg0, arc_size=deg1 - deg0
            )
            end0 = bd.Line((p_out0[0] * MM, p_out0[1] * MM), (p_in0[0] * MM, p_in0[1] * MM))
            face = bd.make_face(bd.Wire([in_arc, end1, out_arc.reversed(), end0]))
            brick = bd.Pos(0.0, 0.0, z0 * MM) * bd.extrude(face, amount=(z1 - z0) * MM)
            assert isinstance(brick, bd.Part)
            brick_part = KilnPart(f"firebox wall {c + 1}.{k_idx}", FIREBOX_KIND, mat, brick)
            if clip_y is not None:
                parts.extend(_intersect_part(brick_part, clip_y))
            elif brick.volume / MM**3 > MIN_PIECE_M3:
                parts.append(brick_part)
        if g.fb_length > cy + 1e-4:
            first_y = g.brick_length / 2 if c % 2 else None
            tan_shape = laid.Shape(
                "firebox tangent brick", g.brick_length, g.fb_front_wall, z1 - z0
            )
            for tag, across_x in (("L", -r_out), ("R", r_in)):
                t_bricks = laid.row(
                    f"firebox wall {tag}",
                    c + 1,
                    mat,
                    "y",
                    cy,
                    g.fb_length,
                    across_x,
                    z0,
                    first=first_y,
                    shape=tan_shape,
                )
                parts.extend(_laid_as(t_bricks, FIREBOX_KIND))
    return parts


def firebox_parts(g: ClimbingGeometry, mat: str, dome_mat: str | None = None) -> list[KilnPart]:
    """D-plan coursed firebox wall, AIR/arched STOKING, lintel, grate bars & brick dome."""
    d_mat = dome_mat or mat
    parts: list[KilnPart] = []
    half = g.width / 2
    r_in = half
    r_out = half + g.fb_front_wall
    r_ov = r_out + g.overcoat
    cy = r_out  # semicircular nose runs from y = 0..r_out, straight tangent if fb_length > r_out

    # Analytical concentric D-plan solids for overcoat apron and lintel derivation
    inner_dplan = _dplan_prism(r_in, cy, g.fb_length, 0.0, g.fb_springing)
    brick_dplan = _dplan_prism(r_out, cy, g.fb_length, 0.0, g.fb_springing)
    ov_dplan = _dplan_prism(r_ov, cy, g.fb_length, 0.0, g.fb_springing)
    fb_wall_raw = brick_dplan - inner_dplan
    assert isinstance(fb_wall_raw, bd.Part)
    apron_raw = ov_dplan - brick_dplan
    assert isinstance(apron_raw, bd.Part)

    air_cut = box(
        (-g.air_width / 2, -g.overcoat - 0.05, 0.0),
        (g.air_width / 2, g.fb_front_wall + 0.12, g.air_height),
    )
    lintel_y1 = g.fb_front_wall + 0.08
    lintel_w = g.air_width + 0.15
    lintel_box = box(
        (-lintel_w / 2, -0.02, g.air_height),
        (lintel_w / 2, lintel_y1, g.air_height + g.lintel),
    )
    # Segmental round-headed stoking mouth above the 5" lintel (Olsen Fig. 8-7 & p.200)
    z0_s = g.air_height + g.lintel
    w_s, h_s = g.stoke_width, g.stoke_height
    arch_r = min(0.30 * w_s, 0.35 * h_s)
    r_arch = (arch_r**2 + (w_s / 2) ** 2) / (2 * arch_r)
    z_cen = z0_s + h_s - r_arch
    theta_s = math.asin(min(1.0, (w_s / 2) / r_arch))
    stoke_pts = [(-w_s / 2, z0_s), (-w_s / 2, z0_s + h_s - arch_r)]
    for k in range(1, 12):
        ang = -theta_s + 2 * theta_s * k / 12
        stoke_pts.append((r_arch * math.sin(ang), z_cen + r_arch * math.cos(ang)))
    stoke_pts.extend([(w_s / 2, z0_s + h_s - arch_r), (w_s / 2, z0_s)])
    stoke_cut = profile(stoke_pts, -g.overcoat - 0.05, g.fb_front_wall + 0.12)

    # Distinct 5" lintel block nested cleanly into lintel slot over jamb shoulders
    lintel_keep = common(fb_wall_raw, lintel_box)
    fb_cutters = [air_cut, lintel_box, stoke_cut]
    ov_cutters = [air_cut, stoke_cut]
    if g.fb_side_stoke is not None:
        fsw, fsh, fsz, fsy = g.fb_side_stoke
        side_stoke_cut = box(
            (-r_ov - 0.1, fsy - fsw / 2, fsz), (r_ov + 0.1, fsy + fsw / 2, fsz + fsh)
        )
        fb_cutters.append(side_stoke_cut)
        ov_cutters.append(side_stoke_cut)

    fb_bricks = _firebox_wall_bricks(g, r_in, r_out, cy, mat)
    parts.extend(_cut_many(fb_bricks, fb_cutters))
    parts.append(KilnPart("firebox air/stoke lintel", PORT_KIND, mat, lintel_keep))

    # Retaining wall at pit_back trimmed to inner D-plan firebox void
    ret_y0 = g.fb_front_wall + g.pit_length
    ret_y1 = ret_y0 + g.retaining_wall
    inner_void = _dplan_prism(r_in, cy, g.fb_length, 0.0, g.pit_depth + g.grate_depth + 0.1)
    ret_wall_raw = box((-r_in, ret_y0, 0.0), (r_in, ret_y1, g.pit_depth)) & inner_void
    assert isinstance(ret_wall_raw, bd.Part)
    parts.append(KilnPart("ash-pit retaining wall", FIREBOX_KIND, mat, ret_wall_raw))
    # Front inner grate seat ledge under inner front wall so grate bars bear on masonry
    ledge_z0 = g.pit_depth - g.grate_depth
    parts.append(
        KilnPart(
            "front grate ledge left",
            FIREBOX_KIND,
            mat,
            box(
                (-half * 0.72, 0.0, ledge_z0),
                (-g.grate_strip / 2, g.fb_front_wall + 0.05, g.pit_depth),
            ),
        )
    )
    parts.append(
        KilnPart(
            "front grate ledge right",
            FIREBOX_KIND,
            mat,
            box(
                (g.grate_strip / 2, 0.0, ledge_z0),
                (half * 0.72, g.fb_front_wall + 0.05, g.pit_depth),
            ),
        )
    )
    parts[-2] = KilnPart(
        "front grate ledge left", FIREBOX_KIND, mat, common(parts[-2].solid, inner_void)
    )
    parts[-1] = KilnPart(
        "front grate ledge right", FIREBOX_KIND, mat, common(parts[-1].solid, inner_void)
    )

    # Fanned fireclay grate bars each side of center strip, resting on wall & ledge
    side_span = (half * 0.62) - g.grate_strip / 2
    for sign in (-1.0, 1.0):
        for j in range(g.grate_bars_each_side):
            frac = (j + 0.45) / g.grate_bars_each_side
            x_front = sign * (g.grate_strip / 2 + frac * side_span)
            x_back = sign * (g.grate_strip / 2 + frac * side_span * 0.85)
            hw = g.grate_width / 2
            pts = [
                (x_front - hw, g.fb_front_wall + 0.02),
                (x_front + hw, g.fb_front_wall + 0.02),
                (x_back + hw, ret_y0 + g.retaining_wall * 0.75),
                (x_back - hw, ret_y0 + g.retaining_wall * 0.75),
            ]
            bar_raw = common(prism(pts, g.pit_depth, g.grate_depth), inner_void)
            parts.append(
                KilnPart(
                    f"grate bar {'L' if sign < 0 else 'R'}{j + 1}",
                    GRATE_KIND,
                    GRATE_MAT,
                    bar_raw,
                )
            )

    # Upright firebox overcoat apron (pierced cleanly by AIR, STOKING, & optional side stoke)
    apron = KilnPart("firebox upright overcoat", OVERCOAT_KIND, HILL_MAT, apron_raw)
    parts.extend(_cut_many([apron], ov_cutters))

    # Enclosed D-plan tatami brick dome (revolved staggered courses) + overcoat (pp.95, 200)
    rise = g.fb_crown - g.fb_springing
    parts.extend(_dplan_dome_bricks(g, r_in, r_out, cy, d_mat))
    parts.append(
        KilnPart(
            "firebox dome overcoat",
            OVERCOAT_KIND,
            HILL_MAT,
            _dplan_dome_shell(
                r_out,
                rise + g.fb_arch,
                r_ov,
                rise + g.fb_arch + g.overcoat,
                cy,
                g.fb_length,
                g.fb_springing,
            ),
        )
    )

    return parts


def _partitions(g: ClimbingGeometry, mat: str) -> list[KilnPart]:
    """Cross-walls (wall-fb-1..wall-3-c) in brick courses up to vault abutments."""
    parts: list[KilnPart] = []
    centers_all = g.flue_centers
    half = g.width / 2
    x_span_lo, x_span_hi = -half, half

    # Partition top heights: wall-fb-1 to ch1 springing, inter-chamber to lower springing
    # (upper arch abutment wedge fills the step up to springings[i+1]), wall-3-c to
    # chimney_top_z minus Chamber 3's inside/arch extrados clearance.
    wall_specs: list[tuple[str, float, float, float, float, int]] = [
        (
            "wall-fb-1",
            g.partition_y0[0],
            g.partition_y1[0],
            g.floors[0],
            g.floors[0] + g.springings[0],
            0,
        )
    ]
    for i in range(g.n_chambers - 1):
        z0 = g.floors[i + 1]
        z1 = g.floors[i] + g.springings[i]
        wall_specs.append(
            (f"wall-{i + 1}-{i + 2}", g.partition_y0[i + 1], g.partition_y1[i + 1], z0, z1, i + 1)
        )
    last_w = f"wall-{g.n_chambers}-c"
    wall_specs.append(
        (
            last_w,
            g.partition_y0[-1],
            g.partition_y1[-1],
            g.chimney_base_z,
            g.chimney_top_z,
            g.n_chambers,
        )
    )

    # Solid back-block in courses below exit flues
    bb_courses = round((g.chimney_base_z - g.floors[-1]) / g.brick_thickness)
    back_block_bricks = laid.wall_courses(
        f"{last_w} back-block",
        bb_courses,
        mat,
        "x",
        x_span_lo,
        x_span_hi,
        g.partition_y0[-1],
        g.floors[-1],
        shape=laid.Shape("partition brick", g.brick_length, g.wall_between, g.brick_thickness),
    )
    parts.extend(_laid_as(back_block_bricks, WALL_KIND))

    # Cutter representing last chamber vault & overcoat so wall-N-c rises cleanly above it
    last_arch = g.chamber_arches[-1]
    last_y0 = g.chamber_y0[-1]
    last_drop = g.side_drops[-1]
    if last_drop > 1e-6:
        xs_cut = [
            -half - 0.1,
            *((-half + 2 * half * s / 8) for s in range(9)),
            half + 0.1,
        ]
        last_vault_cutter = _side_domed_ring_loft(
            last_arch,
            last_y0,
            half,
            last_drop,
            xs_cut,
            0.0,
            math.pi,
            -0.05,
            g.arch_thickness + g.overcoat,
            56,
        )
    else:
        clip_pts = [
            (last_y0 + u, z)
            for u, z in last_arch.ring_points(
                0.0, math.pi, -0.05, g.arch_thickness + g.overcoat, steps=56
            )
        ]
        last_vault_cutter = along_profile(clip_pts, -half - 0.1, half + 0.1)

    for label_w, y0, y1, z_sill, z_top, idx in wall_specs:
        thick = y1 - y0
        courses = math.ceil((z_top - z_sill) / g.brick_thickness)
        fw = g.flue_widths[idx]
        flue_openings = [
            ((cx - fw / 2, y0 - 0.01, z_sill), (cx + fw / 2, y1 + 0.01, z_sill + g.flue_height))
            for cx in centers_all[idx]
        ]
        wall_shape = laid.Shape(f"{label_w} brick", g.brick_length, thick, g.brick_thickness)
        bricks = laid.wall_courses(
            label_w,
            courses,
            mat,
            "x",
            x_span_lo,
            x_span_hi,
            y0,
            z_sill,
            shape=wall_shape,
            openings=flue_openings,
        )
        raw_parts = _laid_as(bricks, WALL_KIND)
        cap_cut = box((-half - 0.5, y0 - 0.05, z_top), (half + 0.5, y1 + 0.05, z_top + 2.0))
        cutters = [cap_cut, last_vault_cutter] if idx == g.n_chambers else [cap_cut]
        parts.extend(_cut_many(raw_parts, cutters))
        # Coursed masonry saddle between partition midplane and back half up to chamber springing
        if 0 < idx < g.n_chambers:
            y_mid = (y0 + y1) / 2
            hi_spring = g.floors[idx] + g.springings[idx]
            if hi_spring > z_top + 1e-4:
                ab_courses = math.ceil((hi_spring - z_top) / g.brick_thickness)
                ab_shape = laid.Shape(
                    f"{label_w} abutment brick", g.brick_length, y1 - y_mid, g.brick_thickness
                )
                ab_bricks = laid.wall_courses(
                    f"{label_w} upper abutment",
                    ab_courses,
                    mat,
                    "x",
                    x_span_lo,
                    x_span_hi,
                    y_mid,
                    z_top,
                    shape=ab_shape,
                )
                ab_cap = box(
                    (-half - 0.5, y_mid - 0.05, hi_spring),
                    (half + 0.5, y1 + 0.05, hi_spring + 2.0),
                )
                parts.extend(_cut_many(_laid_as(ab_bricks, WALL_KIND), [ab_cap]))

    # Pointed triangular flame-diffusing pier noses on wall-fb-1 middle piers
    fb_c = centers_all[0]
    pier_xs = [
        (fb_c[i] + g.flue_widths[0] / 2, fb_c[i + 1] - g.flue_widths[0] / 2)
        for i in range(len(fb_c) - 1)
    ]
    start_pier = (len(pier_xs) - g.diffuser_piers) // 2
    for idx, (x0, x1) in enumerate(pier_xs[start_pier : start_pier + g.diffuser_piers], start=1):
        xm = (x0 + x1) / 2
        y_base = g.partition_y0[0]
        parts.append(
            KilnPart(
                f"flame-diffusing pier nose {idx}",
                PIER_KIND,
                mat,
                prism(
                    [(x0, y_base), (xm, y_base - g.diffuser_projection), (x1, y_base)],
                    g.floors[0],
                    g.flue_height,
                ),
            )
        )
    return parts


def _side_walls_doors_ports_and_arches(
    g: ClimbingGeometry, mat: str, arch_mat: str | None = None
) -> list[KilnPart]:
    """Gable brick side walls, arched or slab-lintel doorways (left, right, or both), upper
    side-wall spyholes, aizashiguchi or door stoke ports + brick-seated plugs, staggered tatami
    arch bricks (flat or side-domed), overcoat shells, and radial roof vapour ports."""
    v_mat = arch_mat or mat
    parts: list[KilnPart] = []
    half = g.width / 2
    wall_shape = laid.Shape("side-wall brick", g.brick_length, g.wall_side, g.brick_thickness)
    arches = g.chamber_arches

    # Radial vault vapour-hole cylinder cutters (piercing BOTH arch bricks and overcoat!)
    radial_cutters: list[bd.Part] = []
    if g.vapour_per_chamber > 0:
        for i, arch in enumerate(arches):
            y_start = g.chamber_y0[i]
            u_port = g.lengths[i] * g.vapour_shares[i]
            ratio = (u_port - arch.crown_at) / (arch.span - arch.crown_at)
            theta = math.pi / 2 + math.asin(min(max(ratio, 0.0), 1.0))
            bore_len = g.arch_thickness + g.overcoat + 0.14
            for cx in g.vapour_x_centers:
                x_arch = g.chamber_arch_at(i, cx)
                u_in, z_in, (nu, nz) = x_arch.point_and_normal(theta, -0.05)
                radial_cutters.append(
                    cylinder_at(
                        (cx, y_start + u_in, z_in), (0.0, nu, nz), g.vapour_diameter / 2, bore_len
                    )
                )

    # Chambers: doorways, spyholes, stoke ports, side walls, vaults & overcoats
    for i, arch in enumerate(arches):
        y0 = g.chamber_y0[i]
        fl_z = g.floors[i]
        z_start = fl_z - g.floor_thickness
        drop_i = g.side_drops[i]
        top_z = fl_z + g.crowns[i] + g.arch_thickness
        ch_wall_top = max(top_z, g.chimney_top_z) if i == g.n_chambers - 1 else top_z

        clip_y0 = g.partition_y0[0] if i == 0 else (g.partition_y0[i] + g.partition_y1[i]) / 2
        clip_y1 = (
            g.partition_y1[-1]
            if i == g.n_chambers - 1
            else (g.partition_y0[i + 1] + g.partition_y1[i + 1]) / 2
        )
        seg_y0 = clip_y0
        seg_y1 = g.chimney_y1 + g.chimney_back_wall if i == g.n_chambers - 1 else clip_y1
        clip_vault_box = box(
            (-half - g.wall_side - g.overcoat - 0.1, clip_y0, 0.0),
            (half + g.wall_side + g.overcoat + 0.1, clip_y1, ch_wall_top + 1.0),
        )

        extrados_steps = 56
        extrados_curve: list[tuple[float, float]] = []
        for k in range(extrados_steps + 1):
            theta = math.pi * k / extrados_steps
            u0, zc0, (nu_c, nz_c) = arch.point_and_normal(theta, 0.0)
            sin_f = (zc0 - arch.springing) / arch.rise if arch.rise > 1e-6 else 0.0
            z_in = arch.springing + (arch.rise - drop_i) * sin_f
            extrados_curve.append((u0 + g.arch_thickness * nu_c, z_in + g.arch_thickness * nz_c))
        extrados_pts = [
            (seg_y0 - g.arch_thickness - 0.05, ch_wall_top + 1.0),
            (seg_y0 - g.arch_thickness - 0.05, extrados_curve[0][1]),
            *[(y0 + u, z) for u, z in extrados_curve],
            (seg_y1 + g.arch_thickness + 0.05, extrados_curve[-1][1]),
            (seg_y1 + g.arch_thickness + 0.05, ch_wall_top + 1.0),
        ]
        courses = math.ceil((ch_wall_top - z_start) / g.brick_thickness)
        if i == g.n_chambers - 1:
            # Close final chamber's arch up to max(top_z, chimney_top_z) and step behind wall-N-c
            extrados_pts = [
                (seg_y0 - g.arch_thickness - 0.05, ch_wall_top + 1.0),
                (seg_y0 - g.arch_thickness - 0.05, extrados_curve[0][1]),
                *[(y0 + u, z) for u, z in extrados_curve],
                (g.partition_y1[-1], extrados_curve[-1][1]),
                (g.partition_y1[-1], g.chimney_top_z),
                (seg_y1 + 0.05, g.chimney_top_z),
                (seg_y1 + 0.05, ch_wall_top + 1.0),
            ]
        above_extrados = along_profile(
            extrados_pts,
            -half - g.wall_side - g.overcoat - 0.1,
            half + g.wall_side + g.overcoat + 0.1,
        )
        left_brick_cuts: list[bd.Part] = [above_extrados]
        right_brick_cuts: list[bd.Part] = [above_extrados]
        left_ov_cuts: list[bd.Part] = [above_extrados]
        right_ov_cuts: list[bd.Part] = [above_extrados]

        # 1. Side doorway cutter(s) (arch ring or flat slab lintel) + coursed removable bricking
        dy0 = y0 + g.door_offset
        dy1 = dy0 + g.door_width
        dy_mid = (dy0 + dy1) / 2
        door_r = g.door_width / 2
        straight_h = g.door_height - door_r
        n_door_v = 11
        n_door_seg = 2 * n_door_v
        in_arc_pts: list[tuple[float, float]] = []
        out_arc_pts: list[tuple[float, float]] = []
        r_outer_d = door_r + g.door_arch
        if g.door_head == "arch":
            for k in range(n_door_seg + 1):
                ang = math.pi * k / n_door_seg
                in_arc_pts.append(
                    (dy_mid - door_r * math.cos(ang), fl_z + straight_h + door_r * math.sin(ang))
                )
                out_arc_pts.append(
                    (
                        dy_mid - r_outer_d * math.cos(ang),
                        fl_z + straight_h + r_outer_d * math.sin(ang),
                    )
                )
            door_profile_pts: list[tuple[float, float]] = [
                (dy0, fl_z),
                *in_arc_pts,
                (dy1, fl_z),
            ]
            ring_pts = [*in_arc_pts, *reversed(out_arc_pts)]
        else:
            door_profile_pts = [
                (dy0, fl_z),
                (dy0, fl_z + g.door_height),
                (dy1, fl_z + g.door_height),
                (dy1, fl_z),
            ]
            ring_pts = []
        bearing = min(g.brick_length * 0.4, max(0.05, dy0 - seg_y0 - 0.02))
        door_courses = math.ceil(g.door_height / g.brick_thickness)
        door_shape = laid.Shape(
            "door closure brick", g.brick_length, g.door_brick, g.brick_thickness
        )

        for d_sign in g.door_signs:
            tag = ("L" if d_sign < 0 else "R") if g.door_side == "both" else ""
            x_void_lo, x_void_hi = sorted(
                (d_sign * (half - 0.02), d_sign * (half + g.wall_side + g.overcoat + 0.05))
            )
            door_void = along_profile(door_profile_pts, x_void_lo, x_void_hi)
            x_door_lo, x_door_hi = sorted((d_sign * half, d_sign * (half + g.wall_side)))
            x_rcut_lo, x_rcut_hi = sorted(
                (d_sign * (half - 0.02), d_sign * (half + g.wall_side + 0.02))
            )
            if g.door_head == "arch":
                for v in range(n_door_v):
                    k0, k1 = 2 * v, 2 * (v + 1)
                    v_pts = [
                        in_arc_pts[k0],
                        in_arc_pts[k0 + 1],
                        in_arc_pts[k1],
                        out_arc_pts[k1],
                        out_arc_pts[k0 + 1],
                        out_arc_pts[k0],
                    ]
                    parts.append(
                        KilnPart(
                            f"door-{i + 1}{tag} arch brick {v + 1}",
                            ARCH_KIND,
                            mat,
                            along_profile(v_pts, x_door_lo, x_door_hi),
                        )
                    )
                door_head_cutter = along_profile(ring_pts, x_rcut_lo, x_rcut_hi)
            else:
                parts.append(
                    KilnPart(
                        f"door-{i + 1}{tag} lintel slab",
                        PORT_KIND,
                        mat,
                        box(
                            (x_door_lo, dy0 - bearing, fl_z + g.door_height),
                            (x_door_hi, dy1 + bearing, fl_z + g.door_height + g.door_arch),
                        ),
                    )
                )
                door_head_cutter = box(
                    (x_rcut_lo, dy0 - bearing - 0.01, fl_z + g.door_height - 0.01),
                    (x_rcut_hi, dy1 + bearing + 0.01, fl_z + g.door_height + g.door_arch + 0.01),
                )
            if d_sign < 0:
                left_brick_cuts.extend([door_void, door_head_cutter])
                left_ov_cuts.append(door_void)
            else:
                right_brick_cuts.extend([door_void, door_head_cutter])
                right_ov_cuts.append(door_void)

            x_br_lo, x_br_hi = sorted(
                (d_sign * (half + g.wall_side - g.door_brick), d_sign * (half + g.wall_side))
            )
            door_slab_raw = along_profile(door_profile_pts, x_br_lo, x_br_hi)
            door_raw_bricks = laid.wall_courses(
                f"door-{i + 1}{tag} closure",
                door_courses,
                mat,
                "y",
                dy0,
                dy1,
                x_br_lo,
                fl_z,
                shape=door_shape,
            )
            door_coursed: list[KilnPart] = []
            for idx_b, brick_part in enumerate(_laid_as(door_raw_bricks, DOOR_KIND), start=1):
                brick_named = KilnPart(
                    f"door-{i + 1}{tag} closure {idx_b}", DOOR_KIND, mat, brick_part.solid
                )
                door_coursed.extend(_intersect_part(brick_named, door_slab_raw))
            door_bore_cutters: list[bd.Part] = []
            x_door_out = d_sign * (half + g.wall_side)
            x_plug_in = d_sign * (half + g.wall_side - g.door_brick * 0.5)
            for p_idx, ch_peep in enumerate(g.cone_peep_heights, start=1):
                pz = fl_z + ch_peep
                door_bore_cutters.append(
                    cylinder_at(
                        (x_br_lo - 0.02, dy_mid, pz),
                        (1.0, 0.0, 0.0),
                        g.cone_peep_diameter / 2,
                        g.door_brick + 0.04,
                    )
                )
                plug_stem = cylinder_at(
                    (x_plug_in, dy_mid, pz),
                    (d_sign, 0.0, 0.0),
                    g.cone_peep_diameter * 0.48,
                    g.door_brick * 0.5 + 0.015,
                )
                plug_collar = cylinder_at(
                    (x_door_out, dy_mid, pz),
                    (d_sign, 0.0, 0.0),
                    g.cone_peep_diameter * 0.72,
                    0.015,
                )
                plug_part = plug_stem + plug_collar
                assert isinstance(plug_part, bd.Part)
                parts.append(
                    KilnPart(f"door-{i + 1}{tag} cone spy plug {p_idx}", PLUG_KIND, mat, plug_part)
                )
            if g.stoke_host == "door":
                d_st_z = fl_z + g.side_stoke_height
                door_bore_cutters.append(
                    cylinder_at(
                        (x_br_lo - 0.02, dy_mid, d_st_z),
                        (1.0, 0.0, 0.0),
                        g.side_stoke_diameter / 2,
                        g.door_brick + 0.04,
                    )
                )
                plug_stem = cylinder_at(
                    (x_plug_in, dy_mid, d_st_z),
                    (d_sign, 0.0, 0.0),
                    g.side_stoke_diameter * 0.48,
                    g.door_brick * 0.5 + 0.015,
                )
                plug_collar = cylinder_at(
                    (x_door_out, dy_mid, d_st_z),
                    (d_sign, 0.0, 0.0),
                    g.side_stoke_diameter * 0.68,
                    0.015,
                )
                plug_part = plug_stem + plug_collar
                assert isinstance(plug_part, bd.Part)
                parts.append(KilnPart(f"door-{i + 1}{tag} stoke plug", PLUG_KIND, mat, plug_part))
            if door_bore_cutters:
                parts.extend(_cut_many(door_coursed, door_bore_cutters))
            else:
                parts.extend(door_coursed)

        # 2. Upper side-wall SPYHOLE(s) under vault intrados (56 in sill in chamber 2, Fig. 4-36)
        spy_y = y0 + g.lengths[i] * g.spy_shares[i]
        spy_z = fl_z + g.spy_sills[i] + g.spy_diameter / 2
        for sp_sign in g.spy_signs:
            x_sp_out = sp_sign * (half + g.wall_side + g.overcoat)
            spy_cutter = cylinder_at(
                (x_sp_out + sp_sign * 0.04, spy_y, spy_z),
                (-sp_sign, 0.0, 0.0),
                g.spy_diameter / 2,
                g.wall_side + g.overcoat + 0.08,
            )
            if sp_sign < 0:
                left_brick_cuts.append(spy_cutter)
                left_ov_cuts.append(spy_cutter)
            else:
                right_brick_cuts.append(spy_cutter)
                right_ov_cuts.append(spy_cutter)

        # 3. Aizashiguchi side stoke port cutter(s) when hosted in masonry side walls
        if g.stoke_host == "wall":
            stoke_y = y0 + g.side_stoke_offset
            stoke_z = fl_z + g.side_stoke_height
            for s_sign in g.stoke_signs:
                stag = ("L" if s_sign < 0 else "R") if g.door_side == "both" else ""
                x_brick_out = s_sign * (half + g.wall_side)
                x_ov_stoke = s_sign * (half + g.wall_side + g.overcoat)
                stoke_cutter = cylinder_at(
                    (x_ov_stoke + s_sign * 0.04, stoke_y, stoke_z),
                    (-s_sign, 0.0, 0.0),
                    g.side_stoke_diameter / 2,
                    g.wall_side + g.overcoat + 0.08,
                )
                ov_bezel = cylinder_at(
                    (x_ov_stoke + s_sign * 0.04, stoke_y, stoke_z),
                    (-s_sign, 0.0, 0.0),
                    g.side_stoke_diameter * 0.72,
                    g.overcoat + 0.045,
                )
                stoke_stem = cylinder_at(
                    (x_brick_out, stoke_y, stoke_z),
                    (-s_sign, 0.0, 0.0),
                    g.side_stoke_diameter * 0.48,
                    g.wall_side * 0.5,
                )
                stoke_collar = cylinder_at(
                    (x_brick_out + s_sign * 0.02, stoke_y, stoke_z),
                    (-s_sign, 0.0, 0.0),
                    g.side_stoke_diameter * 0.68,
                    0.02,
                )
                stoke_plug = stoke_stem + stoke_collar
                assert isinstance(stoke_plug, bd.Part)
                parts.append(
                    KilnPart(f"chamber-{i + 1}{stag} stoke plug", PLUG_KIND, mat, stoke_plug)
                )
                if s_sign < 0:
                    left_brick_cuts.append(stoke_cutter)
                    left_ov_cuts.append(ov_bezel)
                else:
                    right_brick_cuts.append(stoke_cutter)
                    right_ov_cuts.append(ov_bezel)

        # 4. Side walls (left & right spandrels clipped at partition midplanes & final extrados)
        left_bricks = laid.wall_courses(
            f"left wall ch{i + 1}",
            courses,
            mat,
            "y",
            seg_y0,
            seg_y1,
            -half - g.wall_side,
            z_start,
            shape=wall_shape,
        )
        right_bricks = laid.wall_courses(
            f"right wall ch{i + 1}",
            courses,
            mat,
            "y",
            seg_y0,
            seg_y1,
            half,
            z_start,
            shape=wall_shape,
        )
        parts.extend(_cut_many(_laid_as(left_bricks, WALL_KIND), left_brick_cuts))
        parts.extend(_cut_many(_laid_as(right_bricks, WALL_KIND), right_brick_cuts))

        # 5. Asymmetric tatami arch laid in 14 staggered brick courses (flat or side-domed)
        n_voussoirs = 14
        arch_bricks: list[KilnPart] = []
        xs_vault = [(-half + half * s / 4) for s in range(9)]
        for v in range(n_voussoirs):
            t0, t1 = math.pi * v / n_voussoirs, math.pi * (v + 1) / n_voussoirs
            if drop_i > 1e-6:
                x_cur = -half
                seg_len = g.brick_length / 2 if v % 2 else g.brick_length
                b_idx = 0
                while half - x_cur > 1e-5:
                    b_idx += 1
                    x_next = min(half, x_cur + seg_len)
                    xs_b = [
                        x_cur,
                        *(xk for xk in xs_vault if x_cur + 1e-5 < xk < x_next - 1e-5),
                        x_next,
                    ]
                    raw_v = _side_domed_ring_loft(
                        arch, y0, half, drop_i, xs_b, t0, t1, 0.0, g.arch_thickness, steps=4
                    )
                    bb_v = raw_v.bounding_box()
                    y_lo_v = bb_v.min.Y / MM
                    y_hi_v = bb_v.max.Y / MM
                    if y_lo_v < clip_y0 - 1e-6 or y_hi_v > clip_y1 + 1e-6:
                        raw_v = common(raw_v, clip_vault_box)
                    if raw_v.volume / MM**3 > MIN_PIECE_M3:
                        arch_bricks.append(
                            KilnPart(
                                f"chamber-{i + 1} arch ring {v + 1}.{b_idx}",
                                ARCH_KIND,
                                v_mat,
                                raw_v,
                            )
                        )
                    x_cur = x_next
                    seg_len = g.brick_length
            else:
                ring_yz = [
                    (y0 + u, z) for u, z in arch.ring_points(t0, t1, 0.0, g.arch_thickness, steps=4)
                ]
                x_cur = -half
                seg_len = g.brick_length / 2 if v % 2 else g.brick_length
                b_idx = 0
                while half - x_cur > 1e-5:
                    b_idx += 1
                    x_next = min(half, x_cur + seg_len)
                    raw_v = common(along_profile(ring_yz, x_cur, x_next), clip_vault_box)
                    if raw_v.volume / MM**3 > MIN_PIECE_M3:
                        arch_bricks.append(
                            KilnPart(
                                f"chamber-{i + 1} arch ring {v + 1}.{b_idx}",
                                ARCH_KIND,
                                v_mat,
                                raw_v,
                            )
                        )
                    x_cur = x_next
                    seg_len = g.brick_length
        parts.extend(_cut_many(arch_bricks, radial_cutters))

        # 6. Clay-straw-earth overcoat wrapping vault roof + side aprons
        ov_cuts = list(radial_cutters)
        if i == g.n_chambers - 1:
            ov_cuts.append(
                box(
                    (-half - g.wall_side - 0.1, g.partition_y0[-1], g.chimney_top_z),
                    (
                        half + g.wall_side + 0.1,
                        g.chimney_y1 + g.chimney_back_wall + 0.1,
                        g.chimney_top_z + g.chimney_cap + 0.5,
                    ),
                )
            )
            # Fill wall-N-c side corners above last vault overcoat up to chimney cap
            ov_wide_pts = _side_domed_ring_pts(
                arch,
                y0,
                half,
                drop_i,
                half,
                0.0,
                math.pi,
                -0.05,
                g.arch_thickness + g.overcoat,
                extrados_steps,
            )
            ov_wide_cut = along_profile(
                ov_wide_pts,
                -half - g.wall_side - g.overcoat - 0.1,
                half + g.wall_side + g.overcoat + 0.1,
            )
            c_z0 = fl_z + g.springings[i]
            c_courses = math.ceil((g.chimney_top_z - c_z0) / g.brick_thickness)
            c_cap_cut = box(
                (-half - g.wall_side - 0.1, g.partition_y0[-1] - 0.05, g.chimney_top_z),
                (half + g.wall_side + 0.1, g.partition_y1[-1] + 0.05, ch_wall_top + 1.0),
            )
            last_w = f"wall-{g.n_chambers}-c"
            for s_lbl, x_c0 in (("L", -half - g.wall_side), ("R", half)):
                raw_c = laid.wall_courses(
                    f"{last_w} corner {s_lbl}",
                    c_courses,
                    mat,
                    "y",
                    g.partition_y0[-1],
                    g.partition_y1[-1],
                    x_c0,
                    c_z0,
                    shape=wall_shape,
                )
                clipped_c: list[KilnPart] = []
                for cp in _laid_as(raw_c, WALL_KIND):
                    clipped_c.extend(_intersect_part(cp, above_extrados))
                parts.extend(_cut_many(clipped_c, [ov_wide_cut, c_cap_cut]))
        if drop_i > 1e-6:
            xs_ov = [
                -half - g.wall_side - g.overcoat,
                *xs_vault,
                half + g.wall_side + g.overcoat,
            ]
            n_ov_arcs = 7
            arc_steps = max(4, extrados_steps // n_ov_arcs)
            ov_panels: list[KilnPart] = []
            for p_idx, (xp0, xp1) in enumerate(pairwise(xs_ov), start=1):
                for a_idx in range(n_ov_arcs):
                    t_a = math.pi * a_idx / n_ov_arcs
                    t_b = math.pi * (a_idx + 1) / n_ov_arcs
                    p_loft = _side_domed_ring_loft(
                        arch,
                        y0,
                        half,
                        drop_i,
                        [xp0, xp1],
                        t_a,
                        t_b,
                        g.arch_thickness,
                        g.arch_thickness + g.overcoat,
                        arc_steps,
                    )
                    bb_p = p_loft.bounding_box()
                    y_lo_p = bb_p.min.Y / MM
                    y_hi_p = bb_p.max.Y / MM
                    if y_lo_p < clip_y0 - 1e-6 or y_hi_p > clip_y1 + 1e-6:
                        p_loft = common(p_loft, clip_vault_box)
                    ov_panels.append(
                        KilnPart(
                            f"chamber-{i + 1} vault overcoat {p_idx}.{a_idx + 1}",
                            OVERCOAT_KIND,
                            HILL_MAT,
                            p_loft,
                        )
                    )
            parts.extend(_cut_many(ov_panels, ov_cuts))
        else:
            ov_yz = [
                (y0 + u, z)
                for u, z in arch.ring_points(
                    0.0,
                    math.pi,
                    g.arch_thickness,
                    g.arch_thickness + g.overcoat,
                    steps=extrados_steps,
                )
            ]
            ov_raw = common(
                along_profile(
                    ov_yz, -half - g.wall_side - g.overcoat, half + g.wall_side + g.overcoat
                ),
                clip_vault_box,
            )
            vault_ov = KilnPart(f"chamber-{i + 1} vault overcoat", OVERCOAT_KIND, HILL_MAT, ov_raw)
            parts.extend(_cut_many([vault_ov], ov_cuts))

        # Side wall overcoat aprons (outer thickness = g.overcoat)
        for sign, side_name in ((-1, "left"), (1, "right")):
            x_in = -half - g.wall_side - g.overcoat if sign < 0 else half + g.wall_side
            x_out = x_in + g.overcoat
            side_cuts = left_ov_cuts if sign < 0 else right_ov_cuts
            apron_part = KilnPart(
                f"chamber-{i + 1} {side_name} overcoat",
                OVERCOAT_KIND,
                HILL_MAT,
                box((x_in, seg_y0, z_start), (x_out, seg_y1, ch_wall_top)),
            )
            parts.extend(_cut_many([apron_part], side_cuts))

    return parts


def _chimney(g: ClimbingGeometry, mat: str) -> list[KilnPart]:
    """5 coursed dividing webs forming 6 rear flue channels, back wall, outlet slot & cap."""
    parts: list[KilnPart] = []
    half = g.width / 2
    y_flue0, y_flue1 = g.chimney_y0, g.chimney_y1
    z0 = g.chimney_base_z
    z_sill = z0 + g.chimney_back_height  # bottom of horizontal rear outlet slot
    z_top = g.chimney_top_z

    # 5 vertical coursed brick webs rising from chimney base up to cover cap (forming 6 flues!)
    fw = g.chimney_flue_width
    web_courses = math.ceil((z_top - z0) / g.brick_thickness)
    web_shape = laid.Shape("chimney web brick", g.brick_length, g.chimney_web, g.brick_thickness)
    web_cap_cut = box(
        (-half - 0.1, y_flue0 - 0.05, z_top), (half + 0.1, y_flue1 + 0.05, z_top + 1.0)
    )
    for j in range(1, g.chimney_flues):
        wx0 = -half + j * fw + (j - 1) * g.chimney_web
        web_bricks = laid.wall_courses(
            f"chimney web {j}",
            web_courses,
            mat,
            "y",
            y_flue0,
            y_flue1,
            wx0,
            z0,
            shape=web_shape,
        )
        parts.extend(_cut_many(_laid_as(web_bricks, CHIMNEY_KIND), [web_cap_cut]))

    # Back wall laid in brick courses up to rear outlet sill + 3 in overcoat
    back_courses = round(g.chimney_back_height / g.brick_thickness)
    back_shape = laid.Shape(
        "chimney back brick", g.brick_length, g.chimney_back_wall, g.brick_thickness
    )
    back_bricks = laid.wall_courses(
        "chimney back wall", back_courses, mat, "x", -half, half, y_flue1, z0, shape=back_shape
    )
    parts.extend(_laid_as(back_bricks, CHIMNEY_KIND))
    parts.append(
        KilnPart(
            "chimney back overcoat",
            OVERCOAT_KIND,
            HILL_MAT,
            box(
                (-half - g.wall_side - g.overcoat, y_flue1 + g.chimney_back_wall, 0.0),
                (
                    half + g.wall_side + g.overcoat,
                    y_flue1 + g.chimney_back_wall + g.overcoat,
                    z_sill,
                ),
            ),
        )
    )

    # Continuous fireclay cover cap slab resting flush on webs, wall-3-c top, and side walls
    parts.append(
        KilnPart(
            "chimney top cover cap",
            CAP_KIND,
            mat,
            box(
                (-half - g.wall_side, g.partition_y0[-1], z_top),
                (half + g.wall_side, y_flue1 + g.chimney_back_wall, z_top + g.chimney_cap),
            ),
        )
    )
    return parts


def _setting(g: ClimbingGeometry) -> list[KilnPart]:
    """Shelf & post ware setting on each stepped chamber floor."""
    parts: list[KilnPart] = []
    # Fit 1 or 2 shelf columns across 73" width cleanly leaving flue & wall clearance
    n_cols = max(1, int((g.width - 2 * g.side_clear) // (g.shelf_length + 0.05)))
    total_w = n_cols * g.shelf_length + (n_cols - 1) * 0.05
    x_start = -total_w / 2
    for i in range(g.n_chambers):
        fl_z = g.floors[i]
        y_center = (g.chamber_y0[i] + g.chamber_y1[i]) / 2
        sy0 = y_center - g.shelf_width / 2
        sy1 = y_center + g.shelf_width / 2
        cur_z = fl_z
        for col in range(n_cols):
            sx0 = x_start + col * (g.shelf_length + 0.05)
            sx1 = sx0 + g.shelf_length
            z_cur = cur_z
            for tier in range(g.setting_tiers):
                for px in (sx0 + g.post_size / 2, sx1 - g.post_size / 2):
                    for py in (sy0 + g.post_size / 2, sy1 - g.post_size / 2):
                        parts.append(
                            KilnPart(
                                f"ch{i + 1} post c{col + 1} t{tier + 1}",
                                POST_KIND,
                                POST_MAT,
                                box(
                                    (px - g.post_size / 2, py - g.post_size / 2, z_cur),
                                    (
                                        px + g.post_size / 2,
                                        py + g.post_size / 2,
                                        z_cur + g.layer_clear,
                                    ),
                                ),
                            )
                        )
                shelf_z = z_cur + g.layer_clear
                parts.append(
                    KilnPart(
                        f"ch{i + 1} shelf c{col + 1} t{tier + 1}",
                        SHELF_KIND,
                        FURN_MAT,
                        box((sx0, sy0, shelf_z), (sx1, sy1, shelf_z + g.shelf_thickness)),
                    )
                )
                z_cur = shelf_z + g.shelf_thickness
    return parts


def _steel_members(g: ClimbingGeometry) -> tuple[Member, ...]:
    """Angle-iron buckstays & top tie bars clamping the side thrust walls flush against overcoat."""
    sec = angle(g.angle_name)
    out_x = g.overall_width / 2
    members: list[Member] = []
    # Pair vertical buckstays at each chamber partition junction + rear chimney corner
    stations: list[tuple[float, float, str]] = [
        (g.partition_y0[0], g.floors[0] + g.crowns[0] + g.arch_thickness + g.overcoat, "fb-1"),
        *[
            (
                g.partition_y0[p_idx],
                g.floors[p_idx] + g.crowns[p_idx] + g.arch_thickness + g.overcoat,
                f"{p_idx}-{p_idx + 1}",
            )
            for p_idx in range(1, g.n_chambers - 1)
        ],
        (g.brick_length_total - sec.leg, g.chimney_top_z + g.chimney_cap, "chimney"),
    ]
    for y_pos, z_top, label_s in stations[: g.buckstays_per_side]:
        # Vertical buckstays outside overcoat (legs point outward away from masonry!)
        members.append(
            Member(
                f"buckstay L {label_s}",
                "buckstay",
                sec,
                (-out_x, y_pos, 0.0),
                "z",
                z_top,
                (-1, 1),
            )
        )
        members.append(
            Member(
                f"buckstay R {label_s}",
                "buckstay",
                sec,
                (out_x, y_pos, 0.0),
                "z",
                z_top,
                (1, 1),
            )
        )
        # Top horizontal cross-tie sitting on top of both vertical buckstays at z = z_top
        members.append(
            Member(
                f"cross-tie {label_s}",
                "tie",
                sec,
                (-out_x - sec.leg, y_pos, z_top),
                "x",
                2 * (out_x + sec.leg),
                (1, 1),
            )
        )
    return tuple(members)


def build(kiln: ClimbingKiln) -> Solid[ClimbingGeometry]:
    """Build the complete OpenCascade B-rep brick, port, spyhole, and steel solid."""
    g = ClimbingGeometry.of(kiln)
    ch_mat = kiln.chambers.material.text()
    ch_arch_mat = (
        kiln.chambers.arch_material.text() if kiln.chambers.arch_material is not None else ch_mat
    )
    fb_mat = kiln.firebox.material.text()
    fb_dome_mat = (
        kiln.firebox.dome_material.text() if kiln.firebox.dome_material is not None else fb_mat
    )
    p_mat = kiln.partitions.material.text()
    cm_mat = kiln.chimney.material.text()
    parts: list[KilnPart] = []
    parts.extend(_hillside(g, p_mat))
    fb_parts = firebox_parts(g, fb_mat, fb_dome_mat)
    half = g.width / 2
    r_out = half + g.fb_front_wall
    rise = g.fb_crown - g.fb_springing
    analytical_dome = _dplan_dome_shell(
        half,
        rise,
        r_out,
        rise + g.fb_arch,
        r_out,
        g.fb_length,
        g.fb_springing,
    )
    parts[1:2] = _cut_part(parts[1], analytical_dome)
    parts.extend(fb_parts)
    parts.extend(_partitions(g, p_mat))
    parts.extend(_side_walls_doors_ports_and_arches(g, ch_mat, ch_arch_mat))
    parts.extend(_chimney(g, cm_mat))
    parts.extend(_setting(g))
    for member in _steel_members(g):
        parts.append(KilnPart(member.name, STEEL_KIND, "structural steel", member.solid))
    return Solid(g, tuple(parts))


def steel_weight(kiln: ClimbingKiln) -> float:
    return steel.weight(_steel_members(ClimbingGeometry.of(kiln)))
