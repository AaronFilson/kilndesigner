"""Parametric OpenCASCADE (`build123d`) mold kits for cast Mizzou burner ports (v4.3).

Two kits are built directly from parametric B-Rep geometry (zero binary STEP/STL files in git):

1. **Main 3+3 Ribbon Burner Port (`1-1/2"` Sch 40 Socket)**:
   Raised-curb cast block with `6 × Ø3/8"` steel-rod ports in a splitterless `3+3` layout,
   reusable 3-piece `P2` V-keystone compression core, optional `P1` sacrificial hollow dome,
   `42°` kinematic V-groove outer mold shells, `#113` O-ring dry-face cones (`42.5°`), and
   `0.60 mm × 42°` elephant's-foot base chamfers.

2. **Zero-Gap Ransome P8SSC Pilot Port (`4–6 psi` Propane Piggyback)**:
   `7.67"` (`194.7 mm`) corner-filling refractory block for the 10-brick (2.5" IFB) kiln ring,
   with dual opposing cross-ignition side outlets (`2 × Ø5/8"` rods, yaw `10.96°`, elevation
   `35.28°`), two vertical center outlets (`2 × Ø3/8"` rods), 1-piece zero-undercut bell core,
   and `42.5°` dry-face `#113` O-ring glands (`#114` seals on the `Ø5/8"` side rods).

Both kits export in two drop-in print-bed editions with `SUPPORTS = OFF`:
- ``standard``: seamless outer shells (`<= 201.6 × 157.7 mm`, fits 210×250, 220×220, 256×256 beds).
- ``compact_180mm``: steel-bolted `X = 0` split shells (`<= 157.7 × 132.0 mm`, fits 180×180 beds).
"""

from __future__ import annotations

import math
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import build123d as bd
import numpy as np
import trimesh
from OCP.BRepCheck import BRepCheck_Analyzer  # pyright: ignore[reportAttributeAccessIssue]

IN = 25.4
PLA_DENSITY_G_CM3 = 1.24
OVERHANG_LIMIT_DEG = 44.5

MoldKind = Literal["main", "pilot"]
MoldBed = Literal["standard", "compact_180mm"]
ExportKind = Literal["main", "pilot", "all"]
ExportBed = Literal["standard", "compact_180mm", "both"]

_VALID_KINDS: tuple[MoldKind, ...] = ("main", "pilot")
_VALID_BEDS: tuple[MoldBed, ...] = ("standard", "compact_180mm")
_VALID_EXPORT_KINDS: tuple[ExportKind, ...] = ("main", "pilot", "all")
_VALID_EXPORT_BEDS: tuple[ExportBed, ...] = ("standard", "compact_180mm", "both")

# ---------------------------------------------------------------------------
# Shared Kiln Ring & Refractory Block Envelope Constants (mm)
# ---------------------------------------------------------------------------
N_SIDES = 10
BRICK_OUTER_L = 9.00 * IN  # 228.60 mm
BRICK_THK = 2.50 * IN  # 63.50 mm
HALF_ANG_RAD = math.radians(180.0 / N_SIDES)  # 18.0 deg
TURN_ANG_DEG = 360.0 / N_SIDES  # 36.0 deg
TURN_ANG_RAD = math.radians(TURN_ANG_DEG)
APOTHEM_OUT = (0.5 * BRICK_OUTER_L) / math.tan(HALF_ANG_RAD)  # 351.779 mm
APOTHEM_IN = APOTHEM_OUT - BRICK_THK  # 288.279 mm
FACET_IN_L = 2.0 * APOTHEM_IN * math.tan(HALF_ANG_RAD)  # 187.335 mm

BLOCK_L = 7.00 * IN  # 177.80 mm
UPPER_W = 2.50 * IN  # 63.50 mm
UPPER_DRAFT_SIDE = 0.45
LOWER_Y_MIN = -0.55 * IN  # -13.97 mm
LOWER_Y_MAX = 2.85 * IN  # +72.39 mm
Y_SOCK = 0.5 * (LOWER_Y_MIN + LOWER_Y_MAX)  # 29.210 mm
LOWER_DRAFT_SIDE = 0.35
Z_TOP = 0.0
Z_SHLDR = -2.50 * IN  # -63.50 mm
Z_BOT = -5.50 * IN  # -139.70 mm
CURB_H = 0.20 * IN  # 5.08 mm

PED_H = 18.00
Z_PED_TOP = Z_BOT - PED_H  # -157.70 mm
PED_W_X_180 = 76.00
Y_TIE_F = -27.50
Y_TIE_B = +85.92
MOLD_WALL_Y = 11.50
MOLD_SEAM_GAP = 0.15
BP_RIM_H = 3.50
BP_Y = 132.00
SPLIT_X_GAP = 0.10
ELEPHANT_CHAMFER = 0.60

UNISTRUT_L_Y = 165.00
UNISTRUT_W = 41.28
UNISTRUT_H = 20.64
UNISTRUT_THK = 1.90

# ---------------------------------------------------------------------------
# Main 3+3 Burner Port Constants (1-1/2" Sch 40 Socket)
# ---------------------------------------------------------------------------
_MAIN_P_IN = 0.85
_MAIN_G_IN = 1.80
MAIN_X_HOLES_MM: tuple[float, ...] = tuple(
    x * IN
    for x in (
        -_MAIN_G_IN / 2 - 2 * _MAIN_P_IN,
        -_MAIN_G_IN / 2 - _MAIN_P_IN,
        -_MAIN_G_IN / 2,
        _MAIN_G_IN / 2,
        _MAIN_G_IN / 2 + _MAIN_P_IN,
        _MAIN_G_IN / 2 + 2 * _MAIN_P_IN,
    )
)
MAIN_Y_HOLES_MM = 0.780 * IN  # 19.812 mm
D_DOWEL_MM = 0.375 * IN  # 9.525 mm

MAIN_Z_SOCK_TOP = -4.60 * IN  # -116.84 mm
MAIN_R_SOCK_BOT = 27.60
MAIN_R_SOCK_TOP = 27.10

MAIN_Z_CEIL = -2.25 * IN  # -57.15 mm
MAIN_DOME_X_BOT = 26.40
MAIN_DOME_X_TOP = 78.60
MAIN_DOME_Y_BOT_MIN = 12.50
MAIN_DOME_Y_BOT_MAX = 43.20
MAIN_DOME_Y_TOP_MIN = 12.80
MAIN_DOME_Y_TOP_MAX = 28.20
MAIN_Y_STUD = 0.5 * (MAIN_DOME_Y_TOP_MIN + MAIN_DOME_Y_TOP_MAX)  # 20.500 mm
MAIN_DOME_CONE_R_BOT = 26.65
MAIN_DOME_CONE_SLOPE = 0.94  # 43.2 deg from vertical
MAIN_DOME_FILLET_R = 2.5

MAIN_CUP_R_MOUTH = 5.10
MAIN_CUP_R_FLOOR = 4.95
MAIN_CUP_DEPTH = 6.00
MAIN_CUP_CHAMFER = 0.55
MAIN_CUP_TIP_Z = MAIN_Z_CEIL - MAIN_CUP_DEPTH - 5.10

MAIN_KEY_X_BOT = 18.20
MAIN_KEY_ANG_DEG = 4.2
MAIN_KEY_SEAM_GAP = 0.15
MAIN_COLLAR_R = 25.10
MAIN_COLLAR_H = 3.00
MAIN_COLLAR_CLR = 0.22

MAIN_KEY_RIB_Y = 20.50
MAIN_KEY_RIB_BASE_HALF_Y = 4.20
MAIN_KEY_RIB_TIP_HALF_Y = 2.40
MAIN_KEY_RIB_X_IN = 13.60
MAIN_KEY_RIB_X_OUT = 19.90
MAIN_KEY_RIB_Z_TOP = -72.50
MAIN_KEY_RIB_CLR = 0.20

MAIN_MOLD_TOTAL_X = 199.00
MAIN_MOLD_SEAM_Y = Y_SOCK
MAIN_BOLT_X = 94.45
MAIN_BOLT_Z_LOW = -24.00
MAIN_BOLT_Z_HIGH = -124.00
MAIN_PED_W_X_STD = 38.00
MAIN_BP_THK_STD = 14.00
MAIN_BP_THK_180 = 22.00
MAIN_SLV_BOT_Z = Z_BOT - 8.50  # -148.20 mm
MAIN_SLV_JACK_X = 33.50

# ---------------------------------------------------------------------------
# Ransome P8SSC Zero-Gap Pilot Constants
# ---------------------------------------------------------------------------
PILOT_FLOOR_CONTACT_CLR = 0.15
PILOT_UPPER_FLANK_DRAFT = 0.35
PILOT_MAIN_INNER_CORNER_Y = APOTHEM_IN + (
    -0.5 * BLOCK_L * math.sin(TURN_ANG_RAD) + (UPPER_W - APOTHEM_IN) * math.cos(TURN_ANG_RAD)
)  # +54.175 mm

PILOT_MOLD_TOTAL_X = 201.60
PILOT_MOLD_SEAM_Y = 3.08
PILOT_PED_W_X_STD = 48.00
PILOT_LOWER_SHLDR_MAX_X = 83.50
PILOT_BOLT_X = 92.40
PILOT_BOLT_Z_HIGH = -73.50
PILOT_BOLT_Z_LOW = -122.00

PILOT_Z_CEIL = -26.00
PILOT_BELL_Y_BOT_CENTER = 26.50
PILOT_BELL_X_BOT = 1.70 * IN  # 43.18 mm
PILOT_BELL_Y_BOT_HALF = 0.95 * IN  # 24.13 mm
PILOT_BELL_Y_BOT_MIN = PILOT_BELL_Y_BOT_CENTER - PILOT_BELL_Y_BOT_HALF  # +2.37 mm
PILOT_BELL_Y_BOT_MAX = PILOT_BELL_Y_BOT_CENTER + PILOT_BELL_Y_BOT_HALF  # +50.63 mm
PILOT_BELL_X_TOP = 35.80
PILOT_BELL_Y_TOP_MIN = 4.00
PILOT_BELL_Y_TOP_MAX = 39.50
PILOT_BELL_FILLET_R = 9.00
PILOT_Y_STUD = 24.50
PILOT_SLV_FLANGE_Z = Z_BOT - 8.50  # -148.20 mm
PILOT_JACK_NUT_X = 53.50

PILOT_D_SIDE_MM = 0.625 * IN  # 15.875 mm
PILOT_D_MID_MM = 0.375 * IN  # 9.525 mm
PILOT_MAIN_P1_X = -66.04 * math.cos(TURN_ANG_RAD) - (19.812 - APOTHEM_IN) * math.sin(TURN_ANG_RAD)
PILOT_MAIN_P1_Y = APOTHEM_IN + (
    -66.04 * math.sin(TURN_ANG_RAD) + (19.812 - APOTHEM_IN) * math.cos(TURN_ANG_RAD)
)
PILOT_TARGET_Z_OVER_P1 = 34.50
PILOT_SIDE_EXIT_X = 56.50
PILOT_SIDE_EXIT_Y = 23.00

_PILOT_DX = PILOT_MAIN_P1_X - PILOT_SIDE_EXIT_X
_PILOT_DY = PILOT_MAIN_P1_Y - PILOT_SIDE_EXIT_Y
_PILOT_D_HORIZ = math.hypot(_PILOT_DX, _PILOT_DY)
PILOT_SIDE_YAW_DEG = math.degrees(math.atan2(_PILOT_DY, _PILOT_DX))  # ~10.96 deg
PILOT_SIDE_ELEV_DEG = math.degrees(math.atan2(PILOT_TARGET_Z_OVER_P1, _PILOT_D_HORIZ))  # ~35.28 deg
PILOT_SIDE_TILT_VERT_DEG = 90.0 - PILOT_SIDE_ELEV_DEG  # ~54.72 deg

_PILOT_MAG = math.sqrt(_PILOT_DX**2 + _PILOT_DY**2 + PILOT_TARGET_Z_OVER_P1**2)
PILOT_U_SIDE_R: tuple[float, float, float] = (
    _PILOT_DX / _PILOT_MAG,
    _PILOT_DY / _PILOT_MAG,
    PILOT_TARGET_Z_OVER_P1 / _PILOT_MAG,
)

PILOT_MID_PORT_X = 13.50
PILOT_MID_PORT_Y = 33.50
PILOT_BP_THK = 24.00

_MAIN_QTY_NOTES: dict[str, str] = {
    "p2_center_keystone": "1 (reusable P2)",
    "p2_wing_left": "1 (reusable P2)",
    "p2_wing_right": "1 (reusable P2)",
    "socket_collar_sleeve": "1 (reusable)",
    "p1_sacrificial_hollow_dome": "1/pour (opt P1)",
    "mold_front": "1 (reusable)",
    "mold_back": "1 (reusable)",
    "mold_baseplate": "1 (reusable)",
    "mold_front_L": "1 (reusable)",
    "mold_front_R": "1 (reusable)",
    "mold_back_L": "1 (reusable)",
    "mold_back_R": "1 (reusable)",
    "mold_baseplate_L": "1 (reusable)",
    "mold_baseplate_R": "1 (reusable)",
}

_PILOT_QTY_NOTES: dict[str, str] = {
    "pilot_mold_front": "1 (reusable)",
    "pilot_mold_back": "1 (reusable)",
    "pilot_bell_core": "1 (reusable 1-pc)",
    "pilot_baseplate": "1 (reusable)",
    "pilot_mold_front_L": "1 (reusable)",
    "pilot_mold_front_R": "1 (reusable)",
    "pilot_mold_back_L": "1 (reusable)",
    "pilot_mold_back_R": "1 (reusable)",
    "pilot_baseplate_L": "1 (reusable)",
    "pilot_baseplate_R": "1 (reusable)",
}


@dataclass(frozen=True)
class BurnerMoldKit:
    """One parametric burner mold kit oriented flat on ``Z = 0`` for printing."""

    kind: MoldKind
    bed: MoldBed
    parts: dict[str, bd.Part]
    assembly_overlap_mm3: float
    max_footprint_mm: tuple[float, float, float]


@dataclass(frozen=True)
class BurnerMoldPartRecord:
    """Metadata recorded for one exported STL/STEP file in the manifest."""

    name: str
    kit_kind: MoldKind
    bed: MoldBed
    qty_note: str
    size_mm: tuple[float, float, float]
    volume_cm3: float
    est_filament_g: float
    overhang_pct: float
    stl_path: str
    step_path: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary of this part record."""
        return {
            "name": self.name,
            "kit_kind": self.kit_kind,
            "bed": self.bed,
            "qty_note": self.qty_note,
            "size_mm": list(self.size_mm),
            "volume_cm3": self.volume_cm3,
            "est_filament_g": self.est_filament_g,
            "overhang_pct": self.overhang_pct,
            "stl_path": self.stl_path,
            "step_path": self.step_path,
        }


@dataclass(frozen=True)
class BurnerMoldExportManifest:
    """Summary manifest returned by :func:`export_burner_mold_kit`."""

    out_dir: str
    kind: ExportKind
    bed: ExportBed
    kits: tuple[str, ...]
    files: tuple[str, ...]
    readme_path: str
    zip_path: str | None
    max_footprints_mm: dict[str, tuple[float, float, float]]
    assembly_overlaps_mm3: dict[str, float]
    parts: tuple[BurnerMoldPartRecord, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation of this manifest."""
        return {
            "out_dir": self.out_dir,
            "kind": self.kind,
            "bed": self.bed,
            "kits": list(self.kits),
            "files": list(self.files),
            "readme_path": self.readme_path,
            "zip_path": self.zip_path,
            "max_footprints_mm": {k: list(v) for k, v in self.max_footprints_mm.items()},
            "assembly_overlaps_mm3": dict(self.assembly_overlaps_mm3),
            "parts": [p.to_dict() for p in self.parts],
        }


# ---------------------------------------------------------------------------
# Internal Geometry, Validation, and Audit Helpers
# ---------------------------------------------------------------------------
def _validate_bed(bed: str) -> MoldBed:
    if bed not in _VALID_BEDS:
        raise ValueError(f"Unsupported bed {bed!r}; expected one of {_VALID_BEDS}.")
    return bed  # type: ignore[return-value]


def _check_valid_single(shape: bd.Part, label: str) -> None:
    if not BRepCheck_Analyzer(shape.wrapped).IsValid():  # pragma: no cover
        raise RuntimeError(f"OpenCASCADE BRepCheck_Analyzer FAILED on {label}")
    solids = shape.solids()
    shells = shape.shells()
    if len(solids) != 1 or len(shells) != 1:  # pragma: no cover
        raise RuntimeError(
            f"Topology failure on {label}: solids={len(solids)}, shells={len(shells)}"
        )


def _overlap_volume(shape_a: bd.Part, shape_b: bd.Part) -> float:
    inter = shape_a & shape_b
    return float(inter.volume)


def _max_assembly_overlap(bodies: Sequence[bd.Part]) -> float:
    max_ov = 0.0
    for i in range(len(bodies)):
        for j in range(i + 1, len(bodies)):
            ov = _overlap_volume(bodies[i], bodies[j])
            if ov > max_ov:
                max_ov = ov
    return max_ov


def _fuse_all(shapes: Sequence[bd.Part]) -> bd.Part:
    acc = shapes[0]
    for s in shapes[1:]:
        acc = bd.Part((acc + s).wrapped)
    return acc


def _intersect_part(shape_a: bd.Part, shape_b: bd.Part) -> bd.Part:
    return bd.Part((shape_a & shape_b).wrapped)


def _to_trimesh(shape: bd.Part, tol_mm: float = 0.25, ang_tol: float = 0.12) -> trimesh.Trimesh:
    verts_bd, tris = shape.tessellate(tolerance=tol_mm, angular_tolerance=ang_tol)
    verts = np.array([[v.X, v.Y, v.Z] for v in verts_bd], dtype=np.float64)
    faces = np.array(tris, dtype=np.int64)
    mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
    mesh.fix_normals()
    return mesh


def _audit_overhangs_deg(
    mesh: trimesh.Trimesh,
    deg_limit: float = OVERHANG_LIMIT_DEG,
) -> float:
    up_axis = np.array([0.0, 0.0, 1.0])
    fn = mesh.face_normals
    fa = mesh.area_faces
    z_vals = np.sum(mesh.triangles_center * up_axis[None, :], axis=1)
    z_min = float(np.min(z_vals))
    not_bed = (z_vals - z_min) > 0.4
    steep = not_bed & (np.sum(fn * (-up_axis)[None, :], axis=1) > math.cos(math.radians(deg_limit)))
    return 100.0 * float(np.sum(fa[steep])) / max(float(np.sum(fa)), 1e-6)


def _center_on_bed(part: bd.Part) -> bd.Part:
    bb = part.bounding_box()
    cx = 0.5 * (bb.min.X + bb.max.X)
    cy = 0.5 * (bb.min.Y + bb.max.Y)
    placed = bd.Part(part.moved(bd.Pos(-cx, -cy, -bb.min.Z)).wrapped)
    # Place longest horizontal side along X so compact split shells stay <= 158 x 133 mm.
    placed_bb = placed.bounding_box()
    if placed_bb.size.Y > placed_bb.size.X:
        placed = bd.Part(placed.moved(bd.Rot(0, 0, 90)).wrapped)
    return placed


def _max_footprint(parts: dict[str, bd.Part]) -> tuple[float, float, float]:
    max_x = 0.0
    max_y = 0.0
    max_z = 0.0
    for pt in parts.values():
        size = pt.bounding_box().size
        max_x = max(max_x, float(size.X))
        max_y = max(max_y, float(size.Y))
        max_z = max(max_z, float(size.Z))
    return (round(max_x, 3), round(max_y, 3), round(max_z, 3))


def _make_hex_prism(af_mm: float, height_mm: float) -> bd.Part:
    r_circ = af_mm / math.sqrt(3.0)
    pts = [
        (r_circ * math.cos(math.radians(60 * k)), r_circ * math.sin(math.radians(60 * k)))
        for k in range(6)
    ]
    return bd.Part(
        bd.extrude(bd.make_face(bd.Polyline(*pts, close=True)), amount=height_mm).wrapped
    )


def _make_teardrop_bore_along_ray(
    origin_xyz: tuple[float, float, float],
    u_dir: tuple[float, float, float],
    s_min: float,
    s_max: float,
    radius: float,
    crown_axis_world: tuple[float, float, float] | None = None,
) -> bd.Part:
    p0 = (
        origin_xyz[0] + s_min * u_dir[0],
        origin_xyz[1] + s_min * u_dir[1],
        origin_xyz[2] + s_min * u_dir[2],
    )
    length = s_max - s_min
    if crown_axis_world is None:
        pl = bd.Plane(origin=p0, z_dir=u_dir)
        cyl = pl * bd.Cylinder(
            radius=radius,
            height=length,
            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
        )
        return bd.Part(cyl.wrapped)

    dot_cu = sum(crown_axis_world[i] * u_dir[i] for i in range(3))
    px = [crown_axis_world[i] - dot_cu * u_dir[i] for i in range(3)]
    plen = math.sqrt(sum(c * c for c in px))
    x_dir = (px[0] / plen, px[1] / plen, px[2] / plen)
    pl = bd.Plane(origin=p0, x_dir=x_dir, z_dir=u_dir)
    ang_half_apex = math.radians(41.5)
    x_apex = radius / math.sin(ang_half_apex)
    th_tan = math.radians(90.0 - 41.5)
    angles = np.linspace(th_tan, 2.0 * math.pi - th_tan, 36)
    pts = [(x_apex, 0.0)] + [
        (radius * float(math.cos(a)), radius * float(math.sin(a))) for a in angles
    ]
    face = pl * bd.make_face(bd.Polyline(*pts, close=True))
    return bd.Part(bd.extrude(face, amount=length).wrapped)


def _make_v_flute_y(y_face: float, inward_sign: float, z_min: float, z_max: float) -> bd.Part:
    w_half = 3.25
    depth = w_half / math.tan(math.radians(42.0))
    y0 = y_face - inward_sign * 0.40
    w0 = w_half + 0.40 * math.tan(math.radians(42.0))
    y1 = y_face + inward_sign * depth
    pts_xy = [(-w0, y0), (+w0, y0), (0.0, y1)]
    face = bd.Plane.XY.offset(z_min) * bd.make_face(bd.Polyline(*pts_xy, close=True))
    return bd.Part(bd.extrude(face, amount=z_max - z_min).wrapped)


def _make_gabled_wrench_pocket_x(
    x_min: float,
    x_max: float,
    open_pos: float,
    up_dir_sign: float,
    up_axis: Literal["Y", "Z"],
    lat_center: float,
    lat_width: float,
    straight_depth: float,
) -> bd.Part:
    hw = 0.5 * lat_width
    gable_h = hw / math.tan(math.radians(42.0))
    p_open = open_pos - up_dir_sign * 0.60
    p_shldr = open_pos + up_dir_sign * straight_depth
    p_apex = p_shldr + up_dir_sign * gable_h
    if up_axis == "Y":
        pts_yz = [
            (p_open, lat_center - hw),
            (p_shldr, lat_center - hw),
            (p_apex, lat_center),
            (p_shldr, lat_center + hw),
            (p_open, lat_center + hw),
        ]
    else:
        pts_yz = [
            (lat_center - hw, p_open),
            (lat_center + hw, p_open),
            (lat_center + hw, p_shldr),
            (lat_center, p_apex),
            (lat_center - hw, p_shldr),
        ]
    face = bd.Plane.YZ.offset(x_min) * bd.make_face(bd.Polyline(*pts_yz, close=True))
    return bd.Part(bd.extrude(face, amount=x_max - x_min).wrapped)


def _make_seam_key_y(
    y_bed: float,
    up_sgn: float,
    z_c: float,
    span_y: float,
    clr: float,
) -> bd.Part:
    x_tip = 2.00 + clr
    ramp_y = (x_tip + 0.45) / math.tan(math.radians(41.5))
    y0 = y_bed + up_sgn * (3.55 - 0.35 * clr)
    y1 = y0 + up_sgn * ramp_y
    y2 = y1 + up_sgn * (span_y + 0.40 * clr)
    y3 = y2 + up_sgn * ramp_y
    pts_xy = [(-0.45, y0), (x_tip, y1), (x_tip, y2), (-0.45, y3)]
    face = bd.Plane.XY.offset(z_c - 3.0 - clr) * bd.make_face(bd.Polyline(*pts_xy, close=True))
    return bd.Part(bd.extrude(face, amount=6.0 + 2 * clr).wrapped)


def _make_seam_key_z(z_bed: float, y_c: float, z_len: float, clr: float) -> bd.Part:
    z_start = z_bed if clr == 0.0 else (z_bed + 0.4)
    z_sh = z_bed - (z_len - 3.2)
    z_end = z_bed - (z_len + (0.3 if clr > 0 else 0.0))
    x_tip = 2.10 + clr
    pts_xz = [(-0.5, z_start), (x_tip, z_start), (x_tip, z_sh), (-0.5, z_end)]
    face = bd.Plane.XZ.offset(-(y_c + 3.0 + clr)) * bd.make_face(bd.Polyline(*pts_xz, close=True))
    return bd.Part(bd.extrude(face, amount=6.0 + 2 * clr).wrapped)


def _make_unistrut_bridge_pour() -> bd.Part:
    outer = bd.Pos(0.0, Y_SOCK, Z_PED_TOP - 0.5 * UNISTRUT_H) * bd.Box(
        UNISTRUT_W, UNISTRUT_L_Y, UNISTRUT_H
    )
    inner = bd.Pos(0.0, Y_SOCK, Z_PED_TOP - 0.5 * UNISTRUT_H - UNISTRUT_THK) * bd.Box(
        UNISTRUT_W - 2 * UNISTRUT_THK, UNISTRUT_L_Y + 2.0, UNISTRUT_H
    )
    slots = _fuse_all(
        [
            bd.extrude(
                bd.Plane.XY.offset(Z_PED_TOP - UNISTRUT_THK - 1.0)
                * bd.Pos(0.0, Y_SOCK + k * 50.80)
                * bd.SlotOverall(28.58, 14.29, rotation=90.0),
                amount=UNISTRUT_THK + 3.0,
            )
            for k in (-1, 0, 1)
        ]
    )
    return bd.Part(((outer - inner) - slots).wrapped)


def _build_mold_box_pair(
    mold_cavity: bd.Part,
    *,
    mold_total_x: float,
    mold_seam_y: float,
    bolt_x: float,
    bolt_z_low: float,
    bolt_z_high: float,
    locator_z: float,
    ped_w_x: float,
    ped_thk_y: float,
) -> tuple[bd.Part, bd.Part, float, float, float]:
    lw_y = LOWER_Y_MAX - LOWER_Y_MIN
    mold_y_total = (lw_y + 2 * LOWER_DRAFT_SIDE) + 2 * MOLD_WALL_Y
    mold_h = -Z_BOT
    y_min_m = Y_SOCK - 0.5 * mold_y_total
    y_max_m = Y_SOCK + 0.5 * mold_y_total

    ch = ELEPHANT_CHAMFER
    dy_ch = ch / math.tan(math.radians(42.0))
    # Plane.XZ offset(-y) places the sketch at world Y = +y.
    s_f0 = (
        bd.Plane.XZ.offset(-y_min_m)
        * bd.Pos(0.0, 0.5 * Z_BOT)
        * bd.Rectangle(mold_total_x - 2 * ch, mold_h - 2 * ch)
    )
    s_f1 = (
        bd.Plane.XZ.offset(-(y_min_m + dy_ch))
        * bd.Pos(0.0, 0.5 * Z_BOT)
        * bd.Rectangle(mold_total_x, mold_h)
    )
    s_b1 = (
        bd.Plane.XZ.offset(-(y_max_m - dy_ch))
        * bd.Pos(0.0, 0.5 * Z_BOT)
        * bd.Rectangle(mold_total_x, mold_h)
    )
    s_b0 = (
        bd.Plane.XZ.offset(-y_max_m)
        * bd.Pos(0.0, 0.5 * Z_BOT)
        * bd.Rectangle(mold_total_x - 2 * ch, mold_h - 2 * ch)
    )
    mold_blank = (
        bd.loft([s_f0, s_f1], ruled=True)
        + bd.loft([s_f1, s_b1], ruled=True)
        + bd.loft([s_b1, s_b0], ruled=True)
    )

    pf0 = (
        bd.Plane.XZ.offset(-y_min_m)
        * bd.Pos(0.0, Z_BOT - 0.5 * PED_H + 0.2)
        * bd.Rectangle(ped_w_x - 2 * ch, PED_H + 0.4 - 2 * ch)
    )
    pf1 = (
        bd.Plane.XZ.offset(-(y_min_m + dy_ch))
        * bd.Pos(0.0, Z_BOT - 0.5 * PED_H + 0.2)
        * bd.Rectangle(ped_w_x, PED_H + 0.4)
    )
    pf2 = (
        bd.Plane.XZ.offset(-(y_min_m + ped_thk_y))
        * bd.Pos(0.0, Z_BOT - 0.5 * PED_H + 0.2)
        * bd.Rectangle(ped_w_x, PED_H + 0.4)
    )
    ped_front = bd.loft([pf0, pf1], ruled=True) + bd.loft([pf1, pf2], ruled=True)

    pb0 = (
        bd.Plane.XZ.offset(-y_max_m)
        * bd.Pos(0.0, Z_BOT - 0.5 * PED_H + 0.2)
        * bd.Rectangle(ped_w_x - 2 * ch, PED_H + 0.4 - 2 * ch)
    )
    pb1 = (
        bd.Plane.XZ.offset(-(y_max_m - dy_ch))
        * bd.Pos(0.0, Z_BOT - 0.5 * PED_H + 0.2)
        * bd.Rectangle(ped_w_x, PED_H + 0.4)
    )
    pb2 = (
        bd.Plane.XZ.offset(-(y_max_m - ped_thk_y))
        * bd.Pos(0.0, Z_BOT - 0.5 * PED_H + 0.2)
        * bd.Rectangle(ped_w_x, PED_H + 0.4)
    )
    ped_back = bd.loft([pb0, pb1], ruled=True) + bd.loft([pb1, pb2], ruled=True)

    flute_front = _make_v_flute_y(y_min_m, +1.0, Z_PED_TOP - 2.0, Z_TOP + 2.0)
    flute_back = _make_v_flute_y(y_max_m, -1.0, Z_PED_TOP - 2.0, Z_TOP + 2.0)

    bolt_cuts = _fuse_all(
        [
            bd.Pos(sx * bolt_x, Y_SOCK, bz)
            * bd.Rot(90, 0, 0)
            * bd.Cylinder(radius=3.40, height=mold_y_total + 12.0)
            for sx in (-1.0, 1.0)
            for bz in (bolt_z_low, bolt_z_high)
        ]
    )

    mold_whole = bd.Part(
        (
            (mold_blank + ped_front + ped_back) - mold_cavity - bolt_cuts - flute_front - flute_back
        ).wrapped
    )
    f_mask = bd.Pos(0.0, mold_seam_y - 250.0 - 0.5 * MOLD_SEAM_GAP, 0.5 * Z_PED_TOP) * bd.Box(
        500.0, 500.0, 500.0
    )
    b_mask = bd.Pos(0.0, mold_seam_y + 250.0 + 0.5 * MOLD_SEAM_GAP, 0.5 * Z_PED_TOP) * bd.Box(
        500.0, 500.0, 500.0
    )
    mf_raw = _intersect_part(mold_whole, f_mask)
    mb_raw = _intersect_part(mold_whole, b_mask)

    loc_m = _fuse_all(
        [
            bd.Pos(sx * bolt_x, mold_seam_y - 0.5 * MOLD_SEAM_GAP + 2.1, locator_z)
            * bd.Rot(-90, 0, 0)
            * bd.Cone(bottom_radius=3.8, top_radius=1.2, height=4.2)
            for sx in (-1.0, 1.0)
        ]
    )
    loc_f = _fuse_all(
        [
            bd.Pos(sx * bolt_x, mold_seam_y + 0.5 * MOLD_SEAM_GAP + 2.25, locator_z)
            * bd.Rot(-90, 0, 0)
            * bd.Cone(bottom_radius=4.1, top_radius=1.45, height=4.5)
            for sx in (-1.0, 1.0)
        ]
    )
    return (
        bd.Part((mf_raw + loc_m).wrapped),
        bd.Part((mb_raw - loc_f).wrapped),
        mold_y_total,
        y_min_m,
        y_max_m,
    )


# ---------------------------------------------------------------------------
# Main 3+3 Ribbon Burner Port Mold Builders
# ---------------------------------------------------------------------------
def _make_main_dowel_cup_cut(x_mm: float, r_inflate: float = 0.0) -> bd.Part:
    z0 = MAIN_Z_CEIL + 0.4
    z_ch_bot = MAIN_Z_CEIL - MAIN_CUP_CHAMFER
    z_fl = MAIN_Z_CEIL - MAIN_CUP_DEPTH
    z_tip = MAIN_CUP_TIP_Z - r_inflate * 1.15
    r_entry = MAIN_CUP_R_MOUTH + MAIN_CUP_CHAMFER + 0.35 + r_inflate
    r_m = MAIN_CUP_R_MOUTH + r_inflate
    r_f = MAIN_CUP_R_FLOOR + r_inflate
    r_tip = max(0.35, 0.40 + r_inflate)
    pts = [(0.0, z0), (r_entry, z0), (r_m, z_ch_bot), (r_f, z_fl), (r_tip, z_tip), (0.0, z_tip)]
    face = bd.Plane.XZ * bd.make_face(bd.Polyline(*pts, close=True))
    rev = bd.Pos(x_mm, MAIN_Y_HOLES_MM, 0.0) * bd.revolve(
        face.faces()[0], axis=bd.Axis.Z, revolution_arc=360.0
    )
    return bd.Part(rev.wrapped)


def _make_main_dome_envelope(
    inset_yf: float = 0.0,
    inset_yb: float = 0.0,
    z_bot_ext: float = 0.0,
    z_top_in: float = 0.0,
    fillet_r: float = MAIN_DOME_FILLET_R,
    cone_r_inset: float = 0.0,
    x_top_override: float | None = None,
    x_bot_override: float | None = None,
) -> bd.Part:
    zb = MAIN_Z_SOCK_TOP - z_bot_ext
    zt = MAIN_Z_CEIL - z_top_in
    xb = MAIN_DOME_X_BOT if x_bot_override is None else x_bot_override
    xt = MAIN_DOME_X_TOP if x_top_override is None else x_top_override
    pts_xz = [(-xb, zb), (+xb, zb), (+xt, zt), (-xt, zt)]
    prism_xz = bd.extrude(
        bd.Plane.XZ * bd.make_face(bd.Polyline(*pts_xz, close=True)), amount=120.0, both=True
    )
    pts_yz = [
        (MAIN_DOME_Y_BOT_MIN + inset_yf, zb),
        (MAIN_DOME_Y_BOT_MAX - inset_yb, zb),
        (MAIN_DOME_Y_TOP_MAX - inset_yb, zt),
        (MAIN_DOME_Y_TOP_MIN + inset_yf, zt),
    ]
    prism_yz = bd.extrude(
        bd.Plane.YZ * bd.make_face(bd.Polyline(*pts_yz, close=True)), amount=220.0, both=True
    )
    box = prism_xz & prism_yz
    sloped_edges = [
        e
        for e in box.edges()
        if e.geom_type == bd.GeomType.LINE
        and e.length > 30.0
        and abs(e.bounding_box().size.Z) > 30.0
    ]
    box = bd.fillet(sloped_edges, radius=max(0.8, fillet_r))
    cone_h = (zt - zb) + 5.0
    rb = (MAIN_DOME_CONE_R_BOT - cone_r_inset) - z_bot_ext * MAIN_DOME_CONE_SLOPE
    rt = rb + cone_h * MAIN_DOME_CONE_SLOPE
    cone_throat = bd.Pos(0.0, Y_SOCK, zb) * bd.Cone(
        bottom_radius=rb,
        top_radius=rt,
        height=cone_h,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    return bd.Part((box & cone_throat).wrapped)


def _make_trap_key_xy(side: float, clr: float = 0.0) -> bd.Face:
    by = MAIN_KEY_RIB_BASE_HALF_Y + clr * 1.414
    ty = MAIN_KEY_RIB_TIP_HALF_Y + clr
    xin = MAIN_KEY_RIB_X_IN - clr
    xout = MAIN_KEY_RIB_X_OUT + clr
    xmid = 17.40
    pts = [
        (xin, MAIN_KEY_RIB_Y - by),
        (xmid, MAIN_KEY_RIB_Y - by),
        (xout, MAIN_KEY_RIB_Y - ty),
        (xout, MAIN_KEY_RIB_Y + ty),
        (xmid, MAIN_KEY_RIB_Y + by),
        (xin, MAIN_KEY_RIB_Y + by),
    ]
    if side < 0.0:
        pts = [(-px, py) for (px, py) in reversed(pts)]
    return bd.make_face(bd.Polyline(*pts, close=True)).faces()[0]


def _build_main_curb_and_trough() -> bd.Part:
    s0 = bd.Plane.XY.offset(-0.2) * bd.Pos(0.0, 18.75) * bd.RectangleRounded(161.0, 30.5, 6.0)
    s1 = bd.Plane.XY.offset(CURB_H) * bd.Pos(0.0, 18.75) * bd.RectangleRounded(151.0, 20.5, 3.0)
    curb = bd.loft([s0, s1], ruled=True)
    t_cuts = []
    for sgn in (-1.0, 1.0):
        xc = sgn * 44.45
        tb = (
            bd.Plane.XY.offset(-0.3)
            * bd.Pos(xc, MAIN_Y_HOLES_MM)
            * bd.RectangleRounded(58.0, 14.4, 5.2)
        )
        tt = (
            bd.Plane.XY.offset(CURB_H + 0.3)
            * bd.Pos(xc, MAIN_Y_HOLES_MM)
            * bd.RectangleRounded(60.6, 17.0, 6.2)
        )
        t_cuts.append(bd.loft([tb, tt], ruled=True))
    cb = (
        bd.Plane.XY.offset(-0.3)
        * bd.Pos(0.0, MAIN_Y_HOLES_MM)
        * bd.RectangleRounded(34.0, 7.2, 2.5)
    )
    ct = (
        bd.Plane.XY.offset(CURB_H + 0.3)
        * bd.Pos(0.0, MAIN_Y_HOLES_MM)
        * bd.RectangleRounded(36.0, 9.6, 3.2)
    )
    return bd.Part((curb - t_cuts[0] - t_cuts[1] - bd.loft([cb, ct], ruled=True)).wrapped)


def _build_main_baseplate(
    mold_y_total: float, curb: bd.Part, bp_thk: float
) -> tuple[bd.Part, float]:
    ch = ELEPHANT_CHAMFER
    dz_ch = ch / math.tan(math.radians(42.0))
    bp_z_in = 0.05
    bp_z_bot = bp_z_in + bp_thk
    bs_0 = (
        bd.Plane.XY.offset(bp_z_bot)
        * bd.Pos(0.0, Y_SOCK)
        * bd.Rectangle(MAIN_MOLD_TOTAL_X - 2 * ch, BP_Y - 2 * ch)
    )
    bs_1 = (
        bd.Plane.XY.offset(bp_z_bot - dz_ch)
        * bd.Pos(0.0, Y_SOCK)
        * bd.Rectangle(MAIN_MOLD_TOTAL_X, BP_Y)
    )
    bs_2 = bd.Plane.XY.offset(bp_z_in) * bd.Pos(0.0, Y_SOCK) * bd.Rectangle(MAIN_MOLD_TOTAL_X, BP_Y)
    bp_slab = bd.loft([bs_0, bs_1], ruled=True) + bd.loft([bs_1, bs_2], ruled=True)

    rim_out = bd.Pos(0.0, Y_SOCK, bp_z_in - 0.5 * BP_RIM_H) * bd.Box(
        MAIN_MOLD_TOTAL_X, mold_y_total + 7.0, BP_RIM_H
    )
    rim_cut = bd.Pos(0.0, Y_SOCK, bp_z_in - 0.5 * BP_RIM_H - 0.5) * bd.Box(
        MAIN_MOLD_TOTAL_X + 4.0, mold_y_total + 0.70, BP_RIM_H + 1.2
    )
    bp_dowel_holes = _fuse_all(
        [
            bd.Part(
                (
                    (
                        bd.Pos(xm, MAIN_Y_HOLES_MM, -1.0)
                        * bd.Cylinder(
                            radius=0.5 * 9.85,
                            height=bp_z_bot + 3.0,
                            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                        )
                    )
                    + (
                        bd.Pos(xm, MAIN_Y_HOLES_MM, bp_z_bot - 2.40)
                        * bd.Cone(
                            bottom_radius=4.925,
                            top_radius=7.125,
                            height=2.45,
                            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                        )
                    )
                ).wrapped
            )
            for xm in MAIN_X_HOLES_MM
        ]
    )
    bp_tie_holes = bd.Pos(0.0, Y_TIE_F, -5.0) * bd.Cylinder(
        radius=3.50,
        height=bp_z_bot + 10.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    ) + bd.Pos(0.0, Y_TIE_B, -5.0) * bd.Cylinder(
        radius=3.50,
        height=bp_z_bot + 10.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    return (
        bd.Part(((bp_slab + (rim_out - rim_cut)) - curb - bp_dowel_holes - bp_tie_holes).wrapped),
        bp_z_bot,
    )


def _split_main_for_180mm(
    mf_180_whole: bd.Part,
    mb_180_whole: bd.Part,
    bp_180_whole: bd.Part,
    y_min_m: float,
    y_max_m: float,
    bp_z_bot: float,
) -> tuple[dict[str, bd.Part], list[bd.Part]]:
    x_half = 0.5 * SPLIT_X_GAP
    mask_l = bd.Pos(-250.0 - x_half, 30.0, -70.0) * bd.Box(500.0, 500.0, 500.0)
    mask_r = bd.Pos(+250.0 + x_half, 30.0, -70.0) * bd.Box(500.0, 500.0, 500.0)

    bf1 = _make_teardrop_bore_along_ray(
        (0.0, -17.50, -28.00), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, 1.0, 0.0)
    )
    bf2 = _make_teardrop_bore_along_ray(
        (0.0, -16.50, -148.70), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, 1.0, 0.0)
    )
    wf1_l = _make_gabled_wrench_pocket_x(-35.5, -18.0, y_min_m, +1.0, "Y", -28.00, 14.4, 13.5)
    wf1_r = _make_gabled_wrench_pocket_x(+18.0, +35.5, y_min_m, +1.0, "Y", -28.00, 14.4, 13.5)
    wf2_l = bd.Pos(-26.75, -12.0, -148.70) * bd.Box(17.5, 18.5, 14.4)
    wf2_r = bd.Pos(+26.75, -12.0, -148.70) * bd.Box(17.5, 18.5, 14.4)
    mf_cut = mf_180_whole - bf1 - bf2 - wf1_l - wf1_r - wf2_l - wf2_r
    kf_m = _make_seam_key_y(y_min_m, +1.0, -47.5, 8.0, clr=0.0)
    kf_f = _make_seam_key_y(y_min_m, +1.0, -47.5, 8.0, clr=0.20)
    mf_l = bd.Part(((mf_cut & mask_l) + kf_m.moved(bd.Pos(-x_half, 0, 0))).wrapped)
    mf_r = bd.Part(((mf_cut & mask_r) - kf_f.moved(bd.Pos(+x_half, 0, 0))).wrapped)

    bb1 = _make_teardrop_bore_along_ray(
        (0.0, +77.20, -28.00), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, -1.0, 0.0)
    )
    bb2 = _make_teardrop_bore_along_ray(
        (0.0, +74.90, -148.70), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, -1.0, 0.0)
    )
    wb1_l = _make_gabled_wrench_pocket_x(-35.5, -18.0, y_max_m, -1.0, "Y", -28.00, 14.0, 10.2)
    wb1_r = _make_gabled_wrench_pocket_x(+18.0, +35.5, y_max_m, -1.0, "Y", -28.00, 14.0, 10.2)
    wb2_l = bd.Pos(-26.75, +70.4, -148.70) * bd.Box(17.5, 18.5, 14.4)
    wb2_r = bd.Pos(+26.75, +70.4, -148.70) * bd.Box(17.5, 18.5, 14.4)
    mb_cut = mb_180_whole - bb1 - bb2 - wb1_l - wb1_r - wb2_l - wb2_r
    kb_m = _make_seam_key_y(y_max_m, -1.0, -47.5, 5.5, clr=0.0)
    kb_f = _make_seam_key_y(y_max_m, -1.0, -47.5, 5.5, clr=0.20)
    mb_l = bd.Part(((mb_cut & mask_l) + kb_m.moved(bd.Pos(-x_half, 0, 0))).wrapped)
    mb_r = bd.Part(((mb_cut & mask_r) - kb_f.moved(bd.Pos(+x_half, 0, 0))).wrapped)

    bp_b1 = _make_teardrop_bore_along_ray(
        (0.0, -9.50, +14.80), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, 0.0, -1.0)
    )
    bp_b2 = _make_teardrop_bore_along_ray(
        (0.0, +63.50, +14.80), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, 0.0, -1.0)
    )
    wbp1_l = _make_gabled_wrench_pocket_x(-35.5, -18.0, bp_z_bot, -1.0, "Z", -9.50, 13.6, 12.0)
    wbp1_r = _make_gabled_wrench_pocket_x(+18.0, +35.5, bp_z_bot, -1.0, "Z", -9.50, 13.6, 12.0)
    wbp2_l = _make_gabled_wrench_pocket_x(-35.5, -18.0, bp_z_bot, -1.0, "Z", +63.50, 13.6, 12.0)
    wbp2_r = _make_gabled_wrench_pocket_x(+18.0, +35.5, bp_z_bot, -1.0, "Z", +63.50, 13.6, 12.0)
    bp_cut = bp_180_whole - bp_b1 - bp_b2 - wbp1_l - wbp1_r - wbp2_l - wbp2_r

    kbp_m = _make_seam_key_z(bp_z_bot, +45.5, 16.5, clr=0.0)
    kbp_f = _make_seam_key_z(bp_z_bot, +45.5, 16.5, clr=0.20)
    bp_l = bd.Part(((bp_cut & mask_l) + kbp_m.moved(bd.Pos(-x_half, 0, 0))).wrapped)
    bp_r = bd.Part(((bp_cut & mask_r) - kbp_f.moved(bd.Pos(+x_half, 0, 0))).wrapped)

    split_bolts = [
        bd.Part(
            (
                bd.Pos(0.0, y_b, z_b) * bd.Rot(0, 90, 0) * bd.Cylinder(radius=3.175, height=48.0)
            ).wrapped
        )
        for y_b, z_b in [
            (-17.50, -28.00),
            (-16.50, -148.70),
            (+77.20, -28.00),
            (+74.90, -148.70),
            (-9.50, +14.80),
            (+63.50, +14.80),
        ]
    ]
    return (
        {
            "mold_front_L": mf_l,
            "mold_front_R": mf_r,
            "mold_back_L": mb_l,
            "mold_back_R": mb_r,
            "mold_baseplate_L": bp_l,
            "mold_baseplate_R": bp_r,
        },
        split_bolts,
    )


def _build_main_cast_block_and_cores() -> tuple[bd.Part, bd.Part, dict[str, bd.Part]]:
    dome_solid = _make_main_dome_envelope()
    su0 = (
        bd.Plane.XY.offset(Z_TOP)
        * bd.Pos(0.0, 0.5 * UPPER_W)
        * bd.RectangleRounded(BLOCK_L, UPPER_W, 6.0)
    )
    su1 = (
        bd.Plane.XY.offset(Z_SHLDR - 0.5)
        * bd.Pos(0.0, 0.5 * UPPER_W)
        * bd.RectangleRounded(BLOCK_L - 2 * UPPER_DRAFT_SIDE, UPPER_W - 2 * UPPER_DRAFT_SIDE, 5.8)
    )
    upper_plug = bd.loft([su0, su1], ruled=True)

    lw_y = LOWER_Y_MAX - LOWER_Y_MIN
    sl0 = (
        bd.Plane.XY.offset(Z_SHLDR) * bd.Pos(0.0, Y_SOCK) * bd.RectangleRounded(BLOCK_L, lw_y, 7.5)
    )
    sl1 = (
        bd.Plane.XY.offset(Z_BOT)
        * bd.Pos(0.0, Y_SOCK)
        * bd.RectangleRounded(BLOCK_L + 2 * LOWER_DRAFT_SIDE, lw_y + 2 * LOWER_DRAFT_SIDE, 7.8)
    )
    lower_body = bd.loft([sl0, sl1], ruled=True)

    curb = _build_main_curb_and_trough()
    sock_void = bd.Pos(0.0, Y_SOCK, Z_BOT - 0.5) * bd.Cone(
        bottom_radius=MAIN_R_SOCK_BOT,
        top_radius=MAIN_R_SOCK_TOP,
        height=(MAIN_Z_SOCK_TOP - Z_BOT) + 1.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    dowels_cut = _fuse_all(
        [
            bd.Pos(xm, MAIN_Y_HOLES_MM, MAIN_Z_CEIL - 0.2)
            * bd.Cylinder(
                radius=0.5 * D_DOWEL_MM,
                height=(-MAIN_Z_CEIL + CURB_H + 2.0),
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
            for xm in MAIN_X_HOLES_MM
        ]
    )
    mizzou_block = bd.Part(
        ((upper_plug + lower_body + curb) - dome_solid - sock_void - dowels_cut).wrapped
    )

    sec_sock = bd.section(dome_solid, section_by=bd.Plane.XY.offset(MAIN_Z_SOCK_TOP + 0.05))
    dome_foot = bd.extrude(sec_sock.faces()[0], amount=-(MAIN_COLLAR_H + 0.35))
    col_cyl = bd.Pos(0.0, Y_SOCK, MAIN_Z_SOCK_TOP - MAIN_COLLAR_H) * bd.Cone(
        bottom_radius=MAIN_COLLAR_R - 0.15,
        top_radius=MAIN_COLLAR_R,
        height=MAIN_COLLAR_H + 1.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    collar_3pc = dome_foot & col_cyl

    slv_body = bd.Pos(0.0, Y_SOCK, Z_BOT) * bd.Cone(
        bottom_radius=MAIN_R_SOCK_BOT - 0.08,
        top_radius=MAIN_R_SOCK_TOP - 0.08,
        height=(MAIN_Z_SOCK_TOP - Z_BOT) - 0.05,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    slv_flange_cyl = bd.Pos(0.0, Y_SOCK, MAIN_SLV_BOT_Z) * bd.Cylinder(
        radius=MAIN_R_SOCK_BOT - 0.08,
        height=(Z_BOT - MAIN_SLV_BOT_Z) + 0.5,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    ears_2d = (
        bd.Plane.XY.offset(MAIN_SLV_BOT_Z)
        * bd.Pos(0.0, Y_SOCK)
        * bd.RectangleRounded(86.0, 24.0, 5.0)
    )
    slv_ears = bd.extrude(ears_2d, amount=7.50)
    slv_collar_cup = bd.Pos(0.0, Y_SOCK, MAIN_Z_SOCK_TOP - MAIN_COLLAR_H - 0.35) * bd.Cone(
        bottom_radius=MAIN_COLLAR_R + MAIN_COLLAR_CLR,
        top_radius=MAIN_COLLAR_R + MAIN_COLLAR_CLR + 0.35,
        height=MAIN_COLLAR_H + 0.65,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    slv_stud_hole = bd.Pos(0.0, MAIN_Y_STUD, MAIN_SLV_BOT_Z - 1.0) * bd.Cylinder(
        radius=3.45,
        height=40.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    slv_jack_cuts = _fuse_all(
        [
            bd.Part(
                (
                    (
                        bd.Pos(sx * MAIN_SLV_JACK_X, Y_SOCK, MAIN_SLV_BOT_Z - 1.0)
                        * bd.Cylinder(
                            radius=3.45,
                            height=12.0,
                            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                        )
                    )
                    + (
                        bd.Pos(sx * MAIN_SLV_JACK_X, Y_SOCK, MAIN_SLV_BOT_Z + 2.90)
                        * _make_hex_prism(11.40, 5.00)
                    )
                ).wrapped
            )
            for sx in (-1.0, 1.0)
        ]
    )
    socket_collar_sleeve = bd.Part(
        (
            (slv_body + slv_flange_cyl + slv_ears) - slv_collar_cup - slv_stud_hole - slv_jack_cuts
        ).wrapped
    )

    ang_r = math.radians(MAIN_KEY_ANG_DEG)
    pl_r = bd.Plane(
        origin=(MAIN_KEY_X_BOT, 0.0, MAIN_Z_SOCK_TOP),
        x_dir=(0, 1, 0),
        z_dir=(math.cos(ang_r), 0.0, math.sin(ang_r)),
    )
    pl_l = bd.Plane(
        origin=(-MAIN_KEY_X_BOT, 0.0, MAIN_Z_SOCK_TOP),
        x_dir=(0, 1, 0),
        z_dir=(-math.cos(ang_r), 0.0, math.sin(ang_r)),
    )
    pl_rw = bd.Plane(
        origin=(MAIN_KEY_X_BOT + MAIN_KEY_SEAM_GAP, 0.0, MAIN_Z_SOCK_TOP),
        x_dir=(0, 1, 0),
        z_dir=(math.cos(ang_r), 0.0, math.sin(ang_r)),
    )
    dome_plus_collar = bd.Part((dome_solid + collar_3pc).wrapped)
    key_raw = (
        dome_plus_collar
        - (pl_r * bd.Pos(0, 0, 250) * bd.Box(500, 500, 500))
        - (pl_l * bd.Pos(0, 0, 250) * bd.Box(500, 500, 500))
    )
    wr_raw = dome_plus_collar & (pl_rw * bd.Pos(0, 0, 250) * bd.Box(500, 500, 500))

    rib_z0 = MAIN_Z_SOCK_TOP - MAIN_COLLAR_H
    rib_h = MAIN_KEY_RIB_Z_TOP - rib_z0
    key_rib_r = bd.extrude(bd.Plane.XY.offset(rib_z0) * _make_trap_key_xy(+1.0, 0.0), amount=rib_h)
    key_rib_l = bd.extrude(bd.Plane.XY.offset(rib_z0) * _make_trap_key_xy(-1.0, 0.0), amount=rib_h)
    grv_z0 = MAIN_Z_SOCK_TOP - MAIN_COLLAR_H - 0.60
    grv_h = (MAIN_KEY_RIB_Z_TOP + 0.40) - grv_z0
    wing_grv_r = bd.extrude(
        bd.Plane.XY.offset(grv_z0) * _make_trap_key_xy(+1.0, MAIN_KEY_RIB_CLR), amount=grv_h
    )

    ks_stud_bore = bd.Pos(0.0, MAIN_Y_STUD, MAIN_Z_SOCK_TOP - MAIN_COLLAR_H - 1.0) * bd.Cylinder(
        radius=3.45,
        height=70.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    ks_top_hex = bd.Pos(0.0, MAIN_Y_STUD, MAIN_Z_CEIL - 5.30) * _make_hex_prism(11.40, 5.80)
    p2_center_keystone = bd.Part(
        ((key_raw + key_rib_r + key_rib_l) - ks_stud_bore - ks_top_hex).wrapped
    )

    cups_r = _fuse_all([_make_main_dowel_cup_cut(xm) for xm in MAIN_X_HOLES_MM[3:]])
    lug_trim_f = bd.Pos(30.0, 14.5 - 50.0, MAIN_Z_SOCK_TOP - MAIN_COLLAR_H - 1.0) * bd.Box(
        40.0,
        100.0,
        MAIN_COLLAR_H + 1.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    p2_wing_right = bd.Part((wr_raw - cups_r - wing_grv_r - lug_trim_f).wrapped)
    p2_wing_left = bd.Part(p2_wing_right.mirror(bd.Plane.YZ).wrapped)

    t_wall_p1 = 1.85
    t_roof = 1.80
    z_ext_p1 = 1.50
    slope_x = (MAIN_DOME_X_TOP - MAIN_DOME_X_BOT) / (MAIN_Z_CEIL - MAIN_Z_SOCK_TOP)
    slope_yb = (MAIN_DOME_Y_BOT_MAX - MAIN_DOME_Y_TOP_MAX) / (MAIN_Z_CEIL - MAIN_Z_SOCK_TOP)
    x_bot_in = MAIN_DOME_X_BOT - t_wall_p1 * math.sqrt(1.0 + slope_x**2) - z_ext_p1 * slope_x
    x_top_in = min(
        63.20,
        MAIN_DOME_X_TOP - t_wall_p1 * math.sqrt(1.0 + slope_x**2) - t_roof * slope_x,
    )
    cone_in_p1 = t_wall_p1 * math.sqrt(1.0 + MAIN_DOME_CONE_SLOPE**2)
    p1_cav_raw = _make_main_dome_envelope(
        inset_yf=2.00,
        inset_yb=2.00 + z_ext_p1 * slope_yb,
        z_bot_ext=z_ext_p1,
        z_top_in=t_roof,
        fillet_r=2.0,
        cone_r_inset=cone_in_p1,
        x_top_override=x_top_in,
        x_bot_override=x_bot_in,
    )
    cup_bosses = _fuse_all([_make_main_dowel_cup_cut(xm, r_inflate=1.85) for xm in MAIN_X_HOLES_MM])
    cups_all = _fuse_all([_make_main_dowel_cup_cut(xm) for xm in MAIN_X_HOLES_MM])
    p1_sacrificial_hollow_dome = bd.Part(
        ((dome_solid - (p1_cav_raw - cup_bosses)) - cups_all).wrapped
    )

    cores = {
        "p2_center_keystone": p2_center_keystone,
        "p2_wing_left": p2_wing_left,
        "p2_wing_right": p2_wing_right,
        "socket_collar_sleeve": socket_collar_sleeve,
        "p1_sacrificial_hollow_dome": p1_sacrificial_hollow_dome,
    }
    return mizzou_block, curb, cores


def _build_main_pour_hardware() -> tuple[bd.Part, bd.Part, bd.Part, bd.Part]:
    unistrut = _make_unistrut_bridge_pour()
    tie_rod_f = bd.Part(
        (
            bd.Pos(0.0, Y_TIE_F, -172.0)
            * bd.Cylinder(
                radius=3.175,
                height=205.0,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
        ).wrapped
    )
    tie_rod_b = bd.Part(
        (
            bd.Pos(0.0, Y_TIE_B, -172.0)
            * bd.Cylinder(
                radius=3.175,
                height=205.0,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
        ).wrapped
    )
    ks_stud_head = bd.Pos(0.0, MAIN_Y_STUD, MAIN_Z_CEIL - 5.15) * _make_hex_prism(11.11, 4.10)
    ks_stud_shank = bd.Pos(0.0, MAIN_Y_STUD, MAIN_Z_CEIL - 5.15 - 115.0) * bd.Cylinder(
        radius=3.175,
        height=115.5,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    return unistrut, tie_rod_f, tie_rod_b, bd.Part((ks_stud_head + ks_stud_shank).wrapped)


def build_main_3plus3_mold_kit(bed: MoldBed = "standard") -> BurnerMoldKit:
    """Build the v4.3 main ``3+3`` splitterless ribbon burner port mold kit."""
    validated_bed = _validate_bed(bed)
    mizzou_block, curb, cores = _build_main_cast_block_and_cores()
    _check_valid_single(mizzou_block, "cast_mizzou_block_v4_3")

    lw_y = LOWER_Y_MAX - LOWER_Y_MIN
    cu0 = (
        bd.Plane.XY.offset(Z_TOP + 0.2)
        * bd.Pos(0.0, 0.5 * UPPER_W)
        * bd.RectangleRounded(BLOCK_L + 0.30, UPPER_W + 0.30, 6.15)
    )
    cu1 = (
        bd.Plane.XY.offset(Z_SHLDR - 0.15)
        * bd.Pos(0.0, 0.5 * UPPER_W)
        * bd.RectangleRounded(
            BLOCK_L - 2 * UPPER_DRAFT_SIDE + 0.30,
            UPPER_W - 2 * UPPER_DRAFT_SIDE + 0.30,
            5.95,
        )
    )
    cl0 = (
        bd.Plane.XY.offset(Z_SHLDR)
        * bd.Pos(0.0, Y_SOCK)
        * bd.RectangleRounded(BLOCK_L + 0.30, lw_y + 0.30, 7.65)
    )
    cl1 = (
        bd.Plane.XY.offset(Z_BOT - 0.4)
        * bd.Pos(0.0, Y_SOCK)
        * bd.RectangleRounded(
            BLOCK_L + 2 * LOWER_DRAFT_SIDE + 0.30,
            lw_y + 2 * LOWER_DRAFT_SIDE + 0.30,
            7.95,
        )
    )
    mold_cavity = bd.Part(
        (bd.loft([cu0, cu1], ruled=True) + bd.loft([cl0, cl1], ruled=True)).wrapped
    )

    unistrut, tie_rod_f, tie_rod_b, ks_steel_stud = _build_main_pour_hardware()
    shared_oriented: dict[str, bd.Part] = {
        "p2_center_keystone": _center_on_bed(cores["p2_center_keystone"]),
        "p2_wing_left": _center_on_bed(cores["p2_wing_left"].moved(bd.Rot(180, 0, 0))),
        "p2_wing_right": _center_on_bed(cores["p2_wing_right"].moved(bd.Rot(180, 0, 0))),
        "socket_collar_sleeve": _center_on_bed(cores["socket_collar_sleeve"]),
        "p1_sacrificial_hollow_dome": _center_on_bed(
            cores["p1_sacrificial_hollow_dome"].moved(bd.Rot(180, 0, 0))
        ),
    }

    if validated_bed == "standard":
        mold_front, mold_back, mold_y_total, _, _ = _build_mold_box_pair(
            mold_cavity,
            mold_total_x=MAIN_MOLD_TOTAL_X,
            mold_seam_y=MAIN_MOLD_SEAM_Y,
            bolt_x=MAIN_BOLT_X,
            bolt_z_low=MAIN_BOLT_Z_LOW,
            bolt_z_high=MAIN_BOLT_Z_HIGH,
            locator_z=-70.0,
            ped_w_x=MAIN_PED_W_X_STD,
            ped_thk_y=MOLD_WALL_Y,
        )
        mold_baseplate, _ = _build_main_baseplate(mold_y_total, curb, MAIN_BP_THK_STD)
        raw_shells = {
            "mold_front": mold_front,
            "mold_back": mold_back,
            "mold_baseplate": mold_baseplate,
        }
        pour_bodies: list[bd.Part] = [
            mizzou_block,
            mold_front,
            mold_back,
            mold_baseplate,
            cores["socket_collar_sleeve"],
            cores["p2_center_keystone"],
            cores["p2_wing_left"],
            cores["p2_wing_right"],
            unistrut,
            tie_rod_f,
            tie_rod_b,
            ks_steel_stud,
        ]
        oriented_shells = {
            "mold_front": _center_on_bed(mold_front.moved(bd.Rot(90, 0, 0))),
            "mold_back": _center_on_bed(mold_back.moved(bd.Rot(-90, 0, 0))),
            "mold_baseplate": _center_on_bed(mold_baseplate.moved(bd.Rot(180, 0, 0))),
        }
    else:
        mf_180_w, mb_180_w, mold_y_total, y_min_m, y_max_m = _build_mold_box_pair(
            mold_cavity,
            mold_total_x=MAIN_MOLD_TOTAL_X,
            mold_seam_y=MAIN_MOLD_SEAM_Y,
            bolt_x=MAIN_BOLT_X,
            bolt_z_low=MAIN_BOLT_Z_LOW,
            bolt_z_high=MAIN_BOLT_Z_HIGH,
            locator_z=-70.0,
            ped_w_x=PED_W_X_180,
            ped_thk_y=22.0,
        )
        bp_180_w, bp_z_bot_180 = _build_main_baseplate(mold_y_total, curb, MAIN_BP_THK_180)
        raw_shells, split_bolts = _split_main_for_180mm(
            mf_180_w, mb_180_w, bp_180_w, y_min_m, y_max_m, bp_z_bot_180
        )
        pour_bodies = [
            mizzou_block,
            *raw_shells.values(),
            cores["socket_collar_sleeve"],
            cores["p2_center_keystone"],
            cores["p2_wing_left"],
            cores["p2_wing_right"],
            unistrut,
            tie_rod_f,
            tie_rod_b,
            ks_steel_stud,
            *split_bolts,
        ]
        oriented_shells = {
            "mold_front_L": _center_on_bed(raw_shells["mold_front_L"].moved(bd.Rot(90, 0, 0))),
            "mold_front_R": _center_on_bed(raw_shells["mold_front_R"].moved(bd.Rot(90, 0, 0))),
            "mold_back_L": _center_on_bed(raw_shells["mold_back_L"].moved(bd.Rot(-90, 0, 0))),
            "mold_back_R": _center_on_bed(raw_shells["mold_back_R"].moved(bd.Rot(-90, 0, 0))),
            "mold_baseplate_L": _center_on_bed(
                raw_shells["mold_baseplate_L"].moved(bd.Rot(180, 0, 0))
            ),
            "mold_baseplate_R": _center_on_bed(
                raw_shells["mold_baseplate_R"].moved(bd.Rot(180, 0, 0))
            ),
        }

    for k, pt in cores.items():
        _check_valid_single(pt, k)
    for k, pt in raw_shells.items():
        _check_valid_single(pt, k)

    parts = {**shared_oriented, **oriented_shells}
    max_ov = _max_assembly_overlap(pour_bodies)
    return BurnerMoldKit(
        kind="main",
        bed=validated_bed,
        parts=parts,
        assembly_overlap_mm3=round(max_ov, 6),
        max_footprint_mm=_max_footprint(parts),
    )


# ---------------------------------------------------------------------------
# Ransome P8SSC Zero-Gap Pilot Mold Builders
# ---------------------------------------------------------------------------
def _make_pilot_upper_floor_polygon(
    z_mm: float,
    wall_clr: float,
    flank_x_loc: float,
    y_inner: float,
) -> bd.Face:
    c36 = math.cos(TURN_ANG_RAD)
    s36 = math.sin(TURN_ANG_RAD)
    x_miter = ((wall_clr - APOTHEM_IN) * c36 - (wall_clr - APOTHEM_IN)) / s36
    x_apex = flank_x_loc * c36 - (wall_clr - APOTHEM_IN) * s36
    y_apex = APOTHEM_IN + flank_x_loc * s36 + (wall_clr - APOTHEM_IN) * c36
    x_inner = (flank_x_loc - (y_inner - APOTHEM_IN) * s36) / c36
    pts = [
        (-x_miter, wall_clr),
        (+x_miter, wall_clr),
        (+x_apex, y_apex),
        (+x_inner, y_inner),
        (-x_inner, y_inner),
        (-x_apex, y_apex),
    ]
    face_2d = bd.fillet(bd.make_face(bd.Polyline(*pts, close=True)).vertices(), radius=1.20)
    return (bd.Plane.XY.offset(z_mm) * face_2d).faces()[0]


def _make_pilot_lower_shoulder_polygon(
    z_mm: float,
    x_max: float,
    y_min: float,
    y_max: float,
    flank_x_loc: float,
) -> bd.Face:
    c36 = math.cos(TURN_ANG_RAD)
    s36 = math.sin(TURN_ANG_RAD)
    y_turn = APOTHEM_IN + (flank_x_loc - x_max * c36) / s36
    x_back = (flank_x_loc - (y_max - APOTHEM_IN) * s36) / c36
    pts = [
        (-x_max, y_min),
        (+x_max, y_min),
        (+x_max, y_turn),
        (+x_back, y_max),
        (-x_back, y_max),
        (-x_max, y_turn),
    ]
    face_2d = bd.fillet(bd.make_face(bd.Polyline(*pts, close=True)).vertices(), radius=5.50)
    return (bd.Plane.XY.offset(z_mm) * face_2d).faces()[0]


def _make_pilot_blank_envelope(mold_clr: float = 0.0) -> bd.Part:
    flank_top = -(0.5 * BLOCK_L + PILOT_FLOOR_CONTACT_CLR) + mold_clr
    flank_shldr = flank_top - PILOT_UPPER_FLANK_DRAFT
    z_u0 = Z_TOP + (0.20 if mold_clr > 0 else 0.0)
    z_u1 = Z_SHLDR - (0.15 if mold_clr > 0 else 0.0)
    fu0 = _make_pilot_upper_floor_polygon(
        z_u0,
        wall_clr=PILOT_FLOOR_CONTACT_CLR - mold_clr,
        flank_x_loc=flank_top,
        y_inner=PILOT_MAIN_INNER_CORNER_Y + mold_clr,
    )
    fu1 = _make_pilot_upper_floor_polygon(
        z_u1,
        wall_clr=PILOT_FLOOR_CONTACT_CLR + 0.30 - mold_clr,
        flank_x_loc=flank_shldr,
        y_inner=PILOT_MAIN_INNER_CORNER_Y - 0.30 + mold_clr,
    )
    upper_plug = bd.loft([fu0, fu1], ruled=True)

    flank_low_top = -(0.5 * BLOCK_L + LOWER_DRAFT_SIDE + 0.35) + mold_clr
    flank_low_bot = flank_low_top + 0.25
    z_l0 = Z_SHLDR + (0.15 if mold_clr > 0 else 0.0)
    z_l1 = Z_BOT - (0.40 if mold_clr > 0 else 0.0)
    fl0 = _make_pilot_lower_shoulder_polygon(
        z_l0,
        x_max=PILOT_LOWER_SHLDR_MAX_X + mold_clr,
        y_min=LOWER_Y_MIN - mold_clr,
        y_max=LOWER_Y_MAX + mold_clr,
        flank_x_loc=flank_low_top,
    )
    fl1 = _make_pilot_lower_shoulder_polygon(
        z_l1,
        x_max=PILOT_LOWER_SHLDR_MAX_X + LOWER_DRAFT_SIDE + mold_clr,
        y_min=LOWER_Y_MIN - LOWER_DRAFT_SIDE - mold_clr,
        y_max=LOWER_Y_MAX + LOWER_DRAFT_SIDE + mold_clr,
        flank_x_loc=flank_low_bot,
    )
    lower_shldr = bd.loft([fl0, fl1], ruled=True)
    bridge_core = bd.Pos(0.0, 26.0, Z_SHLDR) * bd.Box(90.0, 36.0, 2.0)
    return bd.Part((upper_plug + lower_shldr + bridge_core).wrapped)


def _make_pilot_bell_envelope() -> bd.Part:
    pts_xz = [
        (-PILOT_BELL_X_BOT, Z_BOT - 1.2),
        (+PILOT_BELL_X_BOT, Z_BOT - 1.2),
        (+PILOT_BELL_X_TOP, PILOT_Z_CEIL),
        (-PILOT_BELL_X_TOP, PILOT_Z_CEIL),
    ]
    prism_xz = bd.extrude(
        bd.Plane.XZ * bd.make_face(bd.Polyline(*pts_xz, close=True)), amount=120.0, both=True
    )
    pts_yz = [
        (PILOT_BELL_Y_BOT_MIN, Z_BOT - 1.2),
        (PILOT_BELL_Y_BOT_MAX, Z_BOT - 1.2),
        (PILOT_BELL_Y_TOP_MAX, PILOT_Z_CEIL),
        (PILOT_BELL_Y_TOP_MIN, PILOT_Z_CEIL),
    ]
    prism_yz = bd.extrude(
        bd.Plane.YZ * bd.make_face(bd.Polyline(*pts_yz, close=True)), amount=160.0, both=True
    )
    box = prism_xz & prism_yz
    sloped_edges = [
        e
        for e in box.edges()
        if e.geom_type == bd.GeomType.LINE
        and e.length > 50.0
        and abs(e.bounding_box().size.Z) > 50.0
    ]
    return bd.Part(bd.fillet(sloped_edges, radius=PILOT_BELL_FILLET_R).wrapped)


def _split_pilot_for_180mm(
    mf_180_whole: bd.Part,
    mb_180_whole: bd.Part,
    bp_whole: bd.Part,
    y_min_m: float,
    y_max_m: float,
    bp_z_bot: float,
) -> tuple[dict[str, bd.Part], list[bd.Part]]:
    x_half = 0.5 * SPLIT_X_GAP
    mask_l = bd.Pos(-250.0 - x_half, 30.0, -70.0) * bd.Box(500.0, 500.0, 500.0)
    mask_r = bd.Pos(+250.0 + x_half, 30.0, -70.0) * bd.Box(500.0, 500.0, 500.0)

    bf1 = _make_teardrop_bore_along_ray(
        (0.0, -17.50, -28.00), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, 1.0, 0.0)
    )
    bf2 = _make_teardrop_bore_along_ray(
        (0.0, -16.50, -148.70), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, 1.0, 0.0)
    )
    wf1_l = _make_gabled_wrench_pocket_x(-35.5, -18.0, y_min_m, +1.0, "Y", -28.00, 14.4, 13.5)
    wf1_r = _make_gabled_wrench_pocket_x(+18.0, +35.5, y_min_m, +1.0, "Y", -28.00, 14.4, 13.5)
    wf2_l = bd.Pos(-26.75, -12.0, -148.70) * bd.Box(17.5, 18.5, 14.4)
    wf2_r = bd.Pos(+26.75, -12.0, -148.70) * bd.Box(17.5, 18.5, 14.4)
    mf_cut = mf_180_whole - bf1 - bf2 - wf1_l - wf1_r - wf2_l - wf2_r
    kf_m = _make_seam_key_y(y_min_m, +1.0, -47.5, 8.5, clr=0.0)
    kf_f = _make_seam_key_y(y_min_m, +1.0, -47.5, 8.5, clr=0.20)
    mf_l = bd.Part(((mf_cut & mask_l) + kf_m.moved(bd.Pos(-x_half, 0, 0))).wrapped)
    mf_r = bd.Part(((mf_cut & mask_r) - kf_f.moved(bd.Pos(+x_half, 0, 0))).wrapped)

    bb1 = _make_teardrop_bore_along_ray(
        (0.0, +75.90, -28.00), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, -1.0, 0.0)
    )
    bb2 = _make_teardrop_bore_along_ray(
        (0.0, +74.90, -148.70), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, -1.0, 0.0)
    )
    wb1_l = _make_gabled_wrench_pocket_x(-35.5, -18.0, y_max_m, -1.0, "Y", -28.00, 14.4, 13.5)
    wb1_r = _make_gabled_wrench_pocket_x(+18.0, +35.5, y_max_m, -1.0, "Y", -28.00, 14.4, 13.5)
    wb2_l = bd.Pos(-26.75, +70.4, -148.70) * bd.Box(17.5, 18.5, 14.4)
    wb2_r = bd.Pos(+26.75, +70.4, -148.70) * bd.Box(17.5, 18.5, 14.4)
    mb_cut = mb_180_whole - bb1 - bb2 - wb1_l - wb1_r - wb2_l - wb2_r
    kb_m = _make_seam_key_y(y_max_m, -1.0, -47.5, 8.5, clr=0.0)
    kb_f = _make_seam_key_y(y_max_m, -1.0, -47.5, 8.5, clr=0.20)
    mb_l = bd.Part(((mb_cut & mask_l) + kb_m.moved(bd.Pos(-x_half, 0, 0))).wrapped)
    mb_r = bd.Part(((mb_cut & mask_r) - kb_f.moved(bd.Pos(+x_half, 0, 0))).wrapped)

    bp_b1 = _make_teardrop_bore_along_ray(
        (0.0, -4.50, +15.70), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, 0.0, -1.0)
    )
    bp_b2 = _make_teardrop_bore_along_ray(
        (0.0, +63.50, +15.70), (1.0, 0.0, 0.0), -25.0, +25.0, 3.40, (0.0, 0.0, -1.0)
    )
    wbp1_l = _make_gabled_wrench_pocket_x(-35.5, -18.0, bp_z_bot, -1.0, "Z", -4.50, 14.0, 13.5)
    wbp1_r = _make_gabled_wrench_pocket_x(+18.0, +35.5, bp_z_bot, -1.0, "Z", -4.50, 14.0, 13.5)
    wbp2_l = _make_gabled_wrench_pocket_x(-35.5, -18.0, bp_z_bot, -1.0, "Z", +63.50, 14.0, 13.5)
    wbp2_r = _make_gabled_wrench_pocket_x(+18.0, +35.5, bp_z_bot, -1.0, "Z", +63.50, 14.0, 13.5)
    bp_cut = bp_whole - bp_b1 - bp_b2 - wbp1_l - wbp1_r - wbp2_l - wbp2_r

    kbp1_m = _make_seam_key_z(bp_z_bot, +11.0, 18.0, clr=0.0)
    kbp1_f = _make_seam_key_z(bp_z_bot, +11.0, 18.0, clr=0.20)
    kbp2_m = _make_seam_key_z(bp_z_bot, +48.0, 18.0, clr=0.0)
    kbp2_f = _make_seam_key_z(bp_z_bot, +48.0, 18.0, clr=0.20)
    bp_l = bd.Part(
        (
            (bp_cut & mask_l)
            + kbp1_m.moved(bd.Pos(-x_half, 0, 0))
            + kbp2_m.moved(bd.Pos(-x_half, 0, 0))
        ).wrapped
    )
    bp_r = bd.Part(
        (
            (bp_cut & mask_r)
            - kbp1_f.moved(bd.Pos(+x_half, 0, 0))
            - kbp2_f.moved(bd.Pos(+x_half, 0, 0))
        ).wrapped
    )

    split_bolts = [
        bd.Part(
            (
                bd.Pos(0.0, y_b, z_b) * bd.Rot(0, 90, 0) * bd.Cylinder(radius=3.175, height=48.0)
            ).wrapped
        )
        for y_b, z_b in [
            (-17.50, -28.00),
            (-16.50, -148.70),
            (+75.90, -28.00),
            (+74.90, -148.70),
            (-4.50, +15.70),
            (+63.50, +15.70),
        ]
    ]
    return (
        {
            "pilot_mold_front_L": mf_l,
            "pilot_mold_front_R": mf_r,
            "pilot_mold_back_L": mb_l,
            "pilot_mold_back_R": mb_r,
            "pilot_baseplate_L": bp_l,
            "pilot_baseplate_R": bp_r,
        },
        split_bolts,
    )


def _build_pilot_cast_block_core_and_baseplate() -> tuple[bd.Part, bd.Part, bd.Part, float]:
    s_ceil = PILOT_Z_CEIL / PILOT_U_SIDE_R[2]
    pilot_outer_blank = _make_pilot_blank_envelope(mold_clr=0.0)
    bell_void = _make_pilot_bell_envelope()
    side_cut_r = _make_teardrop_bore_along_ray(
        (PILOT_SIDE_EXIT_X, PILOT_SIDE_EXIT_Y, 0.0),
        PILOT_U_SIDE_R,
        s_ceil - 14.0,
        +22.0,
        0.5 * PILOT_D_SIDE_MM,
    )
    side_cut_l = bd.Part(side_cut_r.mirror(bd.Plane.YZ).wrapped)
    mid_cut_r = bd.Pos(+PILOT_MID_PORT_X, PILOT_MID_PORT_Y, PILOT_Z_CEIL - 2.0) * bd.Cylinder(
        radius=0.5 * PILOT_D_MID_MM,
        height=(-PILOT_Z_CEIL + 10.0),
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    mid_cut_l = bd.Pos(-PILOT_MID_PORT_X, PILOT_MID_PORT_Y, PILOT_Z_CEIL - 2.0) * bd.Cylinder(
        radius=0.5 * PILOT_D_MID_MM,
        height=(-PILOT_Z_CEIL + 10.0),
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    cast_pilot_block = bd.Part(
        (pilot_outer_blank - bell_void - side_cut_r - side_cut_l - mid_cut_r - mid_cut_l).wrapped
    )

    core_bell_body = bd.Pos(0.0, 0.0, -0.15) * _make_pilot_bell_envelope()
    ch = ELEPHANT_CHAMFER
    dz_ch = ch / math.tan(math.radians(42.0))
    fl_0 = (
        bd.Plane.XY.offset(PILOT_SLV_FLANGE_Z)
        * bd.Pos(0.0, PILOT_BELL_Y_BOT_CENTER)
        * bd.RectangleRounded(124.0 - 2 * ch, 52.0 - 2 * ch, 9.4)
    )
    fl_1 = (
        bd.Plane.XY.offset(PILOT_SLV_FLANGE_Z + dz_ch)
        * bd.Pos(0.0, PILOT_BELL_Y_BOT_CENTER)
        * bd.RectangleRounded(124.0, 52.0, 10.0)
    )
    fl_2 = (
        bd.Plane.XY.offset(Z_BOT - 0.80)
        * bd.Pos(0.0, PILOT_BELL_Y_BOT_CENTER)
        * bd.RectangleRounded(124.0, 52.0, 10.0)
    )
    core_flange = bd.loft([fl_0, fl_1], ruled=True) + bd.loft([fl_1, fl_2], ruled=True)

    core_stud_bore = bd.Pos(0.0, PILOT_Y_STUD, PILOT_SLV_FLANGE_Z - 1.0) * bd.Cylinder(
        radius=3.45,
        height=130.0,
        align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
    )
    core_top_hex = bd.Pos(0.0, PILOT_Y_STUD, PILOT_Z_CEIL - 5.40) * _make_hex_prism(11.40, 6.00)
    jack_cuts = _fuse_all(
        [
            bd.Part(
                (
                    (
                        bd.Pos(
                            sx * PILOT_JACK_NUT_X,
                            PILOT_BELL_Y_BOT_CENTER,
                            PILOT_SLV_FLANGE_Z - 1.0,
                        )
                        * bd.Cylinder(
                            radius=3.45,
                            height=12.0,
                            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                        )
                    )
                    + (
                        bd.Pos(
                            sx * PILOT_JACK_NUT_X,
                            PILOT_BELL_Y_BOT_CENTER,
                            PILOT_SLV_FLANGE_Z + 2.90,
                        )
                        * _make_hex_prism(11.40, 5.20)
                    )
                ).wrapped
            )
            for sx in (-1.0, 1.0)
        ]
    )
    mid_cups = _fuse_all(
        [
            bd.Part(
                (
                    (
                        bd.Pos(sx * PILOT_MID_PORT_X, PILOT_MID_PORT_Y, PILOT_Z_CEIL - 6.0)
                        * bd.Cylinder(
                            radius=5.15,
                            height=7.0,
                            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                        )
                    )
                    + (
                        bd.Pos(sx * PILOT_MID_PORT_X, PILOT_MID_PORT_Y, PILOT_Z_CEIL - 11.6)
                        * bd.Cone(
                            bottom_radius=0.40,
                            top_radius=5.15,
                            height=5.65,
                            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                        )
                    )
                ).wrapped
            )
            for sx in (-1.0, 1.0)
        ]
    )
    side_cup_r = _make_teardrop_bore_along_ray(
        (PILOT_SIDE_EXIT_X, PILOT_SIDE_EXIT_Y, 0.0),
        PILOT_U_SIDE_R,
        s_ceil - 7.5,
        s_ceil + 18.0,
        0.5 * PILOT_D_SIDE_MM + 0.45,
        crown_axis_world=(0.0, 0.0, 1.0),
    )
    side_cup_l = bd.Part(side_cup_r.mirror(bd.Plane.YZ).wrapped)
    pilot_bell_core = bd.Part(
        (
            (core_bell_body + core_flange)
            - core_stud_bore
            - core_top_hex
            - jack_cuts
            - mid_cups
            - side_cup_r
            - side_cup_l
        ).wrapped
    )

    lw_y = LOWER_Y_MAX - LOWER_Y_MIN
    mold_y_total = (lw_y + 2 * LOWER_DRAFT_SIDE) + 2 * MOLD_WALL_Y
    bp_z_in = 0.05
    bp_z_bot = bp_z_in + PILOT_BP_THK
    bs_0 = (
        bd.Plane.XY.offset(bp_z_bot)
        * bd.Pos(0.0, Y_SOCK)
        * bd.Rectangle(PILOT_MOLD_TOTAL_X - 2 * ch, BP_Y - 2 * ch)
    )
    bs_1 = (
        bd.Plane.XY.offset(bp_z_bot - dz_ch)
        * bd.Pos(0.0, Y_SOCK)
        * bd.Rectangle(PILOT_MOLD_TOTAL_X, BP_Y)
    )
    bs_2 = (
        bd.Plane.XY.offset(bp_z_in) * bd.Pos(0.0, Y_SOCK) * bd.Rectangle(PILOT_MOLD_TOTAL_X, BP_Y)
    )
    bp_slab = bd.loft([bs_0, bs_1], ruled=True) + bd.loft([bs_1, bs_2], ruled=True)
    rim_out = bd.Pos(0.0, Y_SOCK, bp_z_in - 0.5 * BP_RIM_H) * bd.Box(
        PILOT_MOLD_TOTAL_X, mold_y_total + 7.0, BP_RIM_H
    )
    rim_cut = bd.Pos(0.0, Y_SOCK, bp_z_in - 0.5 * BP_RIM_H - 0.5) * bd.Box(
        PILOT_MOLD_TOTAL_X + 4.0, mold_y_total + 0.70, BP_RIM_H + 1.2
    )
    bp_tie_holes = bd.Pos(0.0, Y_TIE_F, -5.0) * bd.Cylinder(
        radius=3.50, height=35.0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    ) + bd.Pos(0.0, Y_TIE_B, -5.0) * bd.Cylinder(
        radius=3.50, height=35.0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    )
    bp_mid_holes = _fuse_all(
        [
            bd.Part(
                (
                    (
                        bd.Pos(sx * PILOT_MID_PORT_X, PILOT_MID_PORT_Y, -2.0)
                        * bd.Cylinder(
                            radius=0.5 * 9.85,
                            height=bp_z_bot + 5.0,
                            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                        )
                    )
                    + (
                        bd.Pos(sx * PILOT_MID_PORT_X, PILOT_MID_PORT_Y, bp_z_bot - 2.40)
                        * bd.Cone(
                            bottom_radius=4.925,
                            top_radius=7.125,
                            height=2.45,
                            align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
                        )
                    )
                ).wrapped
            )
            for sx in (-1.0, 1.0)
        ]
    )
    s_dry = bp_z_bot / PILOT_U_SIDE_R[2]
    bp_side_r = _make_teardrop_bore_along_ray(
        (PILOT_SIDE_EXIT_X, PILOT_SIDE_EXIT_Y, 0.0),
        PILOT_U_SIDE_R,
        -18.0,
        s_dry + 22.0,
        0.5 * PILOT_D_SIDE_MM + 0.20,
        crown_axis_world=(0.0, 0.0, -1.0),
    )
    bp_side_l = bd.Part(bp_side_r.mirror(bd.Plane.YZ).wrapped)
    pilot_baseplate = bd.Part(
        (
            (bp_slab + (rim_out - rim_cut)) - bp_tie_holes - bp_mid_holes - bp_side_r - bp_side_l
        ).wrapped
    )
    return cast_pilot_block, pilot_bell_core, pilot_baseplate, bp_z_bot


def _build_pilot_pour_hardware(bp_z_bot: float) -> list[bd.Part]:
    s_ceil = PILOT_Z_CEIL / PILOT_U_SIDE_R[2]
    s_dry = bp_z_bot / PILOT_U_SIDE_R[2]
    unistrut = _make_unistrut_bridge_pour()
    tie_rod_f = bd.Part(
        (
            bd.Pos(0.0, Y_TIE_F, -172.0)
            * bd.Cylinder(
                radius=3.175, height=205.0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
            )
        ).wrapped
    )
    tie_rod_b = bd.Part(
        (
            bd.Pos(0.0, Y_TIE_B, -172.0)
            * bd.Cylinder(
                radius=3.175, height=205.0, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
            )
        ).wrapped
    )
    stud_head = bd.Pos(0.0, PILOT_Y_STUD, PILOT_Z_CEIL - 5.15) * _make_hex_prism(11.11, 4.10)
    stud_shank = bd.Pos(0.0, PILOT_Y_STUD, PILOT_Z_CEIL - 5.15 - 146.0) * bd.Cylinder(
        radius=3.175, height=146.5, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    )
    clamp_bolts = [
        bd.Part(
            (
                bd.Pos(sx * PILOT_BOLT_X, Y_SOCK, bz)
                * bd.Rot(90, 0, 0)
                * bd.Cylinder(radius=3.175, height=127.0)
            ).wrapped
        )
        for sx in (-1.0, 1.0)
        for bz in (PILOT_BOLT_Z_LOW, PILOT_BOLT_Z_HIGH)
    ]
    rod_side_r = _make_teardrop_bore_along_ray(
        (PILOT_SIDE_EXIT_X, PILOT_SIDE_EXIT_Y, 0.0),
        PILOT_U_SIDE_R,
        s_ceil - 6.5,
        s_dry + 38.0,
        0.5 * PILOT_D_SIDE_MM,
    )
    rod_side_l = bd.Part(rod_side_r.mirror(bd.Plane.YZ).wrapped)
    rod_mid_r = bd.Part(
        (
            bd.Pos(+PILOT_MID_PORT_X, PILOT_MID_PORT_Y, PILOT_Z_CEIL - 5.5)
            * bd.Cylinder(
                radius=0.5 * PILOT_D_MID_MM,
                height=152.4,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
        ).wrapped
    )
    rod_mid_l = bd.Part(
        (
            bd.Pos(-PILOT_MID_PORT_X, PILOT_MID_PORT_Y, PILOT_Z_CEIL - 5.5)
            * bd.Cylinder(
                radius=0.5 * PILOT_D_MID_MM,
                height=152.4,
                align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN),
            )
        ).wrapped
    )
    return [
        unistrut,
        tie_rod_f,
        tie_rod_b,
        bd.Part((stud_head + stud_shank).wrapped),
        *clamp_bolts,
        rod_side_r,
        rod_side_l,
        rod_mid_r,
        rod_mid_l,
    ]


def build_pilot_p8ssc_mold_kit(bed: MoldBed = "standard") -> BurnerMoldKit:
    """Build the v4.3 zero-gap Ransome P8SSC piggyback pilot mold kit."""
    validated_bed = _validate_bed(bed)
    cast_pilot_block, pilot_bell_core, pilot_baseplate, bp_z_bot = (
        _build_pilot_cast_block_core_and_baseplate()
    )
    _check_valid_single(cast_pilot_block, "cast_mizzou_pilot_block")
    _check_valid_single(pilot_bell_core, "pilot_bell_core")
    _check_valid_single(pilot_baseplate, "pilot_baseplate")

    mold_cavity = _make_pilot_blank_envelope(mold_clr=0.15)
    hardware = _build_pilot_pour_hardware(bp_z_bot)

    if validated_bed == "standard":
        mold_front, mold_back, _, _, _ = _build_mold_box_pair(
            mold_cavity,
            mold_total_x=PILOT_MOLD_TOTAL_X,
            mold_seam_y=PILOT_MOLD_SEAM_Y,
            bolt_x=PILOT_BOLT_X,
            bolt_z_low=PILOT_BOLT_Z_LOW,
            bolt_z_high=PILOT_BOLT_Z_HIGH,
            locator_z=-98.0,
            ped_w_x=PILOT_PED_W_X_STD,
            ped_thk_y=MOLD_WALL_Y,
        )
        raw_shells = {
            "pilot_mold_front": mold_front,
            "pilot_mold_back": mold_back,
            "pilot_baseplate": pilot_baseplate,
        }
        pour_bodies: list[bd.Part] = [
            cast_pilot_block,
            mold_front,
            mold_back,
            pilot_baseplate,
            pilot_bell_core,
            *hardware,
        ]
        parts = {
            "pilot_mold_front": _center_on_bed(mold_front.moved(bd.Rot(90, 0, 0))),
            "pilot_mold_back": _center_on_bed(mold_back.moved(bd.Rot(-90, 0, 0))),
            "pilot_bell_core": _center_on_bed(pilot_bell_core),
            "pilot_baseplate": _center_on_bed(pilot_baseplate.moved(bd.Rot(180, 0, 0))),
        }
    else:
        mf_180_w, mb_180_w, _, y_min_m, y_max_m = _build_mold_box_pair(
            mold_cavity,
            mold_total_x=PILOT_MOLD_TOTAL_X,
            mold_seam_y=PILOT_MOLD_SEAM_Y,
            bolt_x=PILOT_BOLT_X,
            bolt_z_low=PILOT_BOLT_Z_LOW,
            bolt_z_high=PILOT_BOLT_Z_HIGH,
            locator_z=-98.0,
            ped_w_x=PED_W_X_180,
            ped_thk_y=22.0,
        )
        raw_shells, split_bolts = _split_pilot_for_180mm(
            mf_180_w, mb_180_w, pilot_baseplate, y_min_m, y_max_m, bp_z_bot
        )
        pour_bodies = [
            cast_pilot_block,
            *raw_shells.values(),
            pilot_bell_core,
            *hardware,
            *split_bolts,
        ]
        parts = {
            "pilot_mold_front_L": _center_on_bed(
                raw_shells["pilot_mold_front_L"].moved(bd.Rot(90, 0, 0))
            ),
            "pilot_mold_front_R": _center_on_bed(
                raw_shells["pilot_mold_front_R"].moved(bd.Rot(90, 0, 0))
            ),
            "pilot_mold_back_L": _center_on_bed(
                raw_shells["pilot_mold_back_L"].moved(bd.Rot(-90, 0, 0))
            ),
            "pilot_mold_back_R": _center_on_bed(
                raw_shells["pilot_mold_back_R"].moved(bd.Rot(-90, 0, 0))
            ),
            "pilot_baseplate_L": _center_on_bed(
                raw_shells["pilot_baseplate_L"].moved(bd.Rot(180, 0, 0))
            ),
            "pilot_baseplate_R": _center_on_bed(
                raw_shells["pilot_baseplate_R"].moved(bd.Rot(180, 0, 0))
            ),
            "pilot_bell_core": _center_on_bed(pilot_bell_core),
        }

    for k, pt in raw_shells.items():
        _check_valid_single(pt, k)

    max_ov = _max_assembly_overlap(pour_bodies)
    return BurnerMoldKit(
        kind="pilot",
        bed=validated_bed,
        parts=parts,
        assembly_overlap_mm3=round(max_ov, 6),
        max_footprint_mm=_max_footprint(parts),
    )


# ---------------------------------------------------------------------------
# Export & Manifest Packaging
# ---------------------------------------------------------------------------
def _resolve_kinds_and_beds(
    kind: ExportKind,
    bed: ExportBed,
) -> tuple[tuple[MoldKind, ...], tuple[MoldBed, ...]]:
    if kind not in _VALID_EXPORT_KINDS:
        raise ValueError(f"Unsupported kind {kind!r}; expected one of {_VALID_EXPORT_KINDS}.")
    if bed not in _VALID_EXPORT_BEDS:
        raise ValueError(f"Unsupported bed {bed!r}; expected one of {_VALID_EXPORT_BEDS}.")
    kinds: tuple[MoldKind, ...] = _VALID_KINDS if kind == "all" else (kind,)
    beds: tuple[MoldBed, ...] = _VALID_BEDS if bed == "both" else (bed,)
    return kinds, beds


def _build_readme_text(
    records: Sequence[BurnerMoldPartRecord],
    max_footprints_mm: dict[str, tuple[float, float, float]],
) -> str:
    lines = [
        "=" * 92,
        "KILNDESIGNER v4.3 — CAST BURNER PORT MOLD KITS (HWI MIZZOU CASTABLE PLUS)",
        "Universal Print-Bed Fit (180 mm Mini to 256+ mm) | SUPPORTS = OFF | 0.6 mm x 42° Chamfers",
        "=" * 92,
        "",
        "SLICER SETTINGS (ALL PARTS PRE-ORIENTED FLAT ON Z = 0):",
        "  - Supports          : OFF (41.5°-43.2° self-supporting cones, 42° V-grooves & gables)",
        "  - Layer Height      : 0.20 mm (0.4 mm nozzle) or 0.24-0.28 mm (0.6 mm nozzle)",
        "  - Wall Loops        : 5 perimeters (2.0+ mm solid shell around rod guides & bolt seats)",
        "  - Top/Bottom Shells : 5 bottom / 6 top layers (enable ironing on baseplates)",
        "  - Infill            : 25-30% Gyroid/Cubic (PETG best; PLA+ works for 2-4 pours)",
        "",
        "HARDWARE & POUR NOTES:",
        '  - Main 3+3 Port     : 6x waxed Ø3/8" rods, #113 O-rings, 1/4"-20 bolts,',
        '                        6.5" shallow Unistrut bridge, 1-1/2" Sch 40 inlet.',
        '  - Pilot P8SSC Port  : 2x waxed Ø5/8" + 2x Ø3/8" rods, #113/#114 O-rings,',
        '                        Ward/Ransome P8SSC (4-6 psi propane, 1/4" Cu line).',
        '  - Compact 180mm Kit : Add 6x 1/4"-20 x 2" bolts at X = 0 split seams.',
        "",
        "KIT FOOTPRINT SUMMARY:",
    ]
    for kit_key, (fx, fy, fz) in max_footprints_mm.items():
        lines.append(f"  {kit_key:<26}: max {fx:5.1f} x {fy:5.1f} x {fz:5.1f} mm")
    lines += [
        "",
        "-" * 92,
        "EXPORTED PARTS:",
        "-" * 92,
    ]
    for rec in records:
        sx, sy, sz = rec.size_mm
        lines.append(
            f"  [{rec.kit_kind}/{rec.bed}] {rec.name + '.stl':<30} {rec.qty_note:<18} "
            f"{sx:5.1f}x{sy:5.1f}x{sz:5.1f} mm  ~{rec.est_filament_g:3.0f}g  "
            f"OH={rec.overhang_pct:4.2f}%"
        )
    lines.append("=" * 92)
    return "\n".join(lines) + "\n"


def export_burner_mold_kit(
    out_dir: Path,
    *,
    kind: ExportKind = "all",
    bed: ExportBed = "both",
    write_zip: bool = True,
) -> BurnerMoldExportManifest:
    """Export parametric burner mold kits as ``.step``, ``.stl``, README, and optional ``.zip``."""
    kinds, beds = _resolve_kinds_and_beds(kind, bed)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    records: list[BurnerMoldPartRecord] = []
    exported_files: list[str] = []
    kit_keys: list[str] = []
    max_footprints_mm: dict[str, tuple[float, float, float]] = {}
    assembly_overlaps_mm3: dict[str, float] = {}

    for k in kinds:
        qty_map = _MAIN_QTY_NOTES if k == "main" else _PILOT_QTY_NOTES
        infill_factor = 0.58 if k == "main" else 0.56
        for b in beds:
            kit = build_main_3plus3_mold_kit(b) if k == "main" else build_pilot_p8ssc_mold_kit(b)
            kit_key = f"{k}_{b}"
            kit_keys.append(kit_key)
            max_footprints_mm[kit_key] = kit.max_footprint_mm
            assembly_overlaps_mm3[kit_key] = kit.assembly_overlap_mm3

            kit_dir = out_path / k / b
            kit_dir.mkdir(parents=True, exist_ok=True)

            for name, pt in kit.parts.items():
                stl_file = kit_dir / f"{name}.stl"
                step_file = kit_dir / f"{name}.step"
                bd.export_stl(pt, str(stl_file))
                bd.export_step(pt, str(step_file))
                exported_files.append(str(stl_file))
                exported_files.append(str(step_file))

                size = pt.bounding_box().size
                vol_cm3 = float(pt.volume) / 1000.0
                mass_mult = 1.0 if "sacrificial" in name else infill_factor
                est_g = vol_cm3 * PLA_DENSITY_G_CM3 * mass_mult
                oh_pct = _audit_overhangs_deg(_to_trimesh(pt))
                records.append(
                    BurnerMoldPartRecord(
                        name=name,
                        kit_kind=k,
                        bed=b,
                        qty_note=qty_map[name],
                        size_mm=(
                            round(float(size.X), 2),
                            round(float(size.Y), 2),
                            round(float(size.Z), 2),
                        ),
                        volume_cm3=round(vol_cm3, 2),
                        est_filament_g=round(est_g, 1),
                        overhang_pct=round(oh_pct, 2),
                        stl_path=str(stl_file),
                        step_path=str(step_file),
                    )
                )

    readme_path = out_path / "README_PRINT_AND_POUR.txt"
    readme_path.write_text(_build_readme_text(records, max_footprints_mm), encoding="utf-8")
    exported_files.append(str(readme_path))

    zip_path_str: str | None = None
    if write_zip:
        zip_file = out_path / f"burner_molds_v4_3_{kind}_{bed}.zip"
        with zipfile.ZipFile(zip_file, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_str in exported_files:
                fp = Path(file_str)
                zf.write(fp, arcname=str(fp.relative_to(out_path)))
        zip_path_str = str(zip_file)

    return BurnerMoldExportManifest(
        out_dir=str(out_path),
        kind=kind,
        bed=bed,
        kits=tuple(kit_keys),
        files=tuple(exported_files),
        readme_path=str(readme_path),
        zip_path=zip_path_str,
        max_footprints_mm=max_footprints_mm,
        assembly_overlaps_mm3=assembly_overlaps_mm3,
        parts=tuple(records),
    )


__all__ = [
    "BurnerMoldExportManifest",
    "BurnerMoldKit",
    "BurnerMoldPartRecord",
    "ExportBed",
    "ExportKind",
    "MoldBed",
    "MoldKind",
    "build_main_3plus3_mold_kit",
    "build_pilot_p8ssc_mold_kit",
    "export_burner_mold_kit",
]
