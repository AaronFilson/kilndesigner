"""Steel in a resolved kiln: rolled sections as named members, each a solid with a weight.

A kiln's frame uses equal-leg angles, C-channels, flat bars, square tubes, I-beams, threaded tie
rods (with optional expansion springs), circular hoop bands, and track rails. Section sizes,
areas, section moduli, and weights come from the AISC Shapes Database v16.0 and Fastenal / ASME
B1.1 tables in docs/research/kiln-hardware.md §4.7 and docs/research/arch-springs.md §3.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Protocol

import build123d as bd

from kilndesigner.resolved.solid import MM, box, cylinder_at, less, profile, revolve_profile

IN = 0.0254
IN2 = IN**2
IN3 = IN**3
LB_PER_FT = 0.45359237 / 0.3048  # kg/m
STEEL_DENSITY = 7850.0  # kg/m³ (EN 1993-1-2 §3.2.2; ~490 lb/ft³)
REFERENCE = "AISC Shapes Database v16.0 (docs/research/kiln-hardware.md §4.7.1)"

# Equal-leg angles: (leg_in, thickness_in, weight_lb_ft, area_in2, sx_in3)
_ANGLES: dict[str, tuple[float, float, float, float, float]] = {
    "L2x2x3/16": (2.0, 0.1875, 2.44, 0.722, 0.188),
    "L2x2x1/4": (2.0, 0.25, 3.19, 0.944, 0.244),
    "L2x2x3/8": (2.0, 0.375, 4.70, 1.37, 0.348),
    "L2-1/2x2-1/2x1/4": (2.5, 0.25, 4.10, 1.19, 0.387),
    "L3x3x3/16": (3.0, 0.1875, 3.71, 1.09, 0.433),
    "L3x3x1/4": (3.0, 0.25, 4.90, 1.44, 0.569),
    "L3x3x5/16": (3.0, 0.3125, 6.10, 1.78, 0.699),
    "L3x3x3/8": (3.0, 0.375, 7.20, 2.11, 0.825),
    "L4x4x1/4": (4.0, 0.25, 6.60, 1.93, 1.03),
    "L4x4x5/16": (4.0, 0.3125, 8.20, 2.40, 1.27),
    "L4x4x3/8": (4.0, 0.375, 9.80, 2.86, 1.50),
    "L4x4x1/2": (4.0, 0.50, 12.8, 3.75, 1.96),
    "L5x5x3/8": (5.0, 0.375, 12.3, 3.65, 2.41),
    "L6x6x1/2": (6.0, 0.50, 19.6, 5.77, 4.59),
}

# American Standard C-channels: (d_in, bf_in, tw_in, tf_in, wt_lb_ft, area_in2, sx_in3)
_CHANNELS: dict[str, tuple[float, float, float, float, float, float, float]] = {
    "C3x4.1": (3.0, 1.41, 0.170, 0.273, 4.1, 1.20, 1.10),
    "C4x5.4": (4.0, 1.58, 0.184, 0.296, 5.4, 1.58, 1.92),
    "C5x6.7": (5.0, 1.75, 0.190, 0.320, 6.7, 1.97, 2.99),
    "C6x8.2": (6.0, 1.92, 0.200, 0.343, 8.2, 2.39, 4.35),
    "C6x10.5": (6.0, 2.03, 0.314, 0.343, 10.5, 3.07, 5.04),
    "C8x11.5": (8.0, 2.26, 0.220, 0.390, 11.5, 3.37, 8.14),
}

# Flat bar sizes (thickness_in, width_in, weight_lb_ft) from kiln-hardware.md §4.7.2
_FLAT_BARS: dict[str, tuple[float, float, float]] = {
    "1/4x1": (0.25, 1.0, 0.85),
    "3/16x2": (0.1875, 2.0, 1.28),
    "1/4x2": (0.25, 2.0, 1.70),
    "1/4x3": (0.25, 3.0, 2.55),
    "1/4x4": (0.25, 4.0, 3.40),
    "3/8x4": (0.375, 4.0, 5.10),
    "1/2x6": (0.50, 6.0, 10.20),
}

# Square HSS tubing (outer_in, wall_in, weight_lb_ft)
_SQUARE_TUBES: dict[str, tuple[float, float, float]] = {
    "1-1/2x1-1/2x1/8": (1.5, 0.125, 2.31),
    "2x2x1/8": (2.0, 0.125, 3.05),
    "2x2x3/16": (2.0, 0.1875, 4.32),
    "3x3x3/16": (3.0, 0.1875, 6.87),
}

# Standard S / W I-beams for overhead hoist rails (d, bf, tw, tf, wt_lb_ft, sx_in3)
_I_BEAMS: dict[str, tuple[float, float, float, float, float, float]] = {
    "S4x7.7": (4.0, 2.66, 0.193, 0.293, 7.7, 3.04),
    "S6x12.5": (6.0, 3.33, 0.232, 0.359, 12.5, 7.37),
    "W6x15": (5.99, 5.99, 0.230, 0.260, 15.0, 9.72),
}

# UNC threaded rod sizes (diameter_in, tpi, tensile_stress_area_in2) per kiln-hardware.md §4.7.3
_TIE_RODS: dict[str, tuple[float, float, float]] = {
    "3/8-16": (0.375, 16.0, 0.0775),
    "1/2-13": (0.500, 13.0, 0.1419),
    "5/8-11": (0.625, 11.0, 0.226),
    "3/4-10": (0.750, 10.0, 0.334),
    "7/8-9": (0.875, 9.0, 0.462),
    "1-8": (1.000, 8.0, 0.606),
}

type Axis = Literal["x", "y", "z"]
# The two axes a member's legs lie along, in the order its heel's signs are given
_ACROSS: dict[Axis, tuple[int, int]] = {"x": (1, 2), "y": (0, 2), "z": (0, 1)}
_ALONG: dict[Axis, int] = {"x": 0, "y": 1, "z": 2}


class SectionLike(Protocol):
    """Minimal section descriptor shared across all steel profiles."""

    @property
    def name(self) -> str: ...

    @property
    def weight(self) -> float: ...


@dataclass(frozen=True)
class Angle:
    """An equal-leg angle's section (m, kg/m, m², m³)."""

    name: str
    leg: float
    thickness: float
    weight: float
    area: float = 0.0
    sx: float = 0.0

    def at_least(self, other: Angle) -> bool:
        """No smaller than another: its leg and its thickness both."""
        return self.leg >= other.leg - 1e-9 and self.thickness >= other.thickness - 1e-9


@dataclass(frozen=True)
class Channel:
    """An American Standard C-channel section (m, kg/m, m², m³)."""

    name: str
    depth: float
    flange: float
    web_thickness: float
    flange_thickness: float
    weight: float
    area: float
    sx: float


@dataclass(frozen=True)
class FlatBar:
    """A flat steel bar section (m, kg/m, m², m³)."""

    name: str
    thickness: float
    width: float
    weight: float
    area: float
    sx_strong: float = 0.0
    sx_weak: float = 0.0


@dataclass(frozen=True)
class SquareTube:
    """A square HSS structural tube section (m, kg/m, m², m³)."""

    name: str
    size: float
    thickness: float
    weight: float
    area: float
    sx: float


@dataclass(frozen=True)
class IBeam:
    """An S- or W-shape I-beam section (m, kg/m, m³)."""

    name: str
    depth: float
    flange: float
    web_thickness: float
    flange_thickness: float
    weight: float
    sx: float


@dataclass(frozen=True)
class TieRodSpec:
    """A UNC coarse threaded rod section (m, kg/m, m²)."""

    name: str
    diameter: float
    threads_per_inch: float
    tensile_area: float
    weight: float


@dataclass(frozen=True)
class SpringSpec:
    """Helical compression spring on a tie-rod end (arch-springs.md §3)."""

    name: str
    outer_diameter: float
    free_length: float
    solid_height: float
    rate_n_per_m: float
    preload_n: float
    max_temp_c: float = 121.0  # 250 °F music wire default (ASTM A228)


def angle(name: str) -> Angle:
    """A rolled equal-leg angle by its name, as 'L3x3x1/4'."""
    size = _ANGLES.get(name)
    if size is None:
        raise ValueError(f"no angle {name!r}; the sections held are: {', '.join(_ANGLES)}")
    leg, thickness, wt, area_in2, sx_in3 = size
    return Angle(
        name,
        leg * IN,
        thickness * IN,
        wt * LB_PER_FT,
        area_in2 * IN2,
        sx_in3 * IN3,
    )


def channel(name: str) -> Channel:
    """An AISC C-channel section by its name, as 'C4x5.4'."""
    row = _CHANNELS.get(name)
    if row is None:
        raise ValueError(f"no channel {name!r}; the sections held are: {', '.join(_CHANNELS)}")
    d, bf, tw, tf, wt, area_in2, sx_in3 = row
    return Channel(
        name,
        d * IN,
        bf * IN,
        tw * IN,
        tf * IN,
        wt * LB_PER_FT,
        area_in2 * IN2,
        sx_in3 * IN3,
    )


def flat_bar(name: str) -> FlatBar:
    """A flat steel bar section by its name, as '1/4x2'."""
    row = _FLAT_BARS.get(name)
    if row is None:
        raise ValueError(f"no flat bar {name!r}; the sections held are: {', '.join(_FLAT_BARS)}")
    t_in, b_in, wt = row
    t, b = t_in * IN, b_in * IN
    return FlatBar(
        name=name,
        thickness=t,
        width=b,
        weight=wt * LB_PER_FT,
        area=b * t,
        sx_strong=t * b**2 / 6.0,
        sx_weak=b * t**2 / 6.0,
    )


def square_tube(name: str) -> SquareTube:
    """A square structural tube by its name, as '2x2x1/8'."""
    row = _SQUARE_TUBES.get(name)
    if row is None:
        raise ValueError(
            f"no square tube {name!r}; the sections held are: {', '.join(_SQUARE_TUBES)}"
        )
    s_in, t_in, wt = row
    s, t = s_in * IN, t_in * IN
    inner = s - 2.0 * t
    area = s**2 - inner**2
    ix = (s**4 - inner**4) / 12.0
    return SquareTube(
        name=name,
        size=s,
        thickness=t,
        weight=wt * LB_PER_FT,
        area=area,
        sx=ix / (s / 2.0),
    )


def i_beam(name: str) -> IBeam:
    """An S- or W-shape I-beam by its name, as 'S6x12.5'."""
    row = _I_BEAMS.get(name)
    if row is None:
        raise ValueError(f"no I-beam {name!r}; the sections held are: {', '.join(_I_BEAMS)}")
    d, bf, tw, tf, wt, sx_in3 = row
    return IBeam(
        name=name,
        depth=d * IN,
        flange=bf * IN,
        web_thickness=tw * IN,
        flange_thickness=tf * IN,
        weight=wt * LB_PER_FT,
        sx=sx_in3 * IN3,
    )


def tie_rod_spec(name: str) -> TieRodSpec:
    """A UNC threaded rod by its name, as '1/2-13'."""
    row = _TIE_RODS.get(name)
    if row is None:
        raise ValueError(f"no tie rod {name!r}; the sizes held are: {', '.join(_TIE_RODS)}")
    d_in, tpi, at_in2 = row
    d = d_in * IN
    area_gross = math.pi * d**2 / 4.0
    return TieRodSpec(
        name=name,
        diameter=d,
        threads_per_inch=tpi,
        tensile_area=at_in2 * IN2,
        weight=area_gross * STEEL_DENSITY,
    )


def default_valve_spring(name: str = "Howards 98442") -> SpringSpec:
    """A 283 lb/in automotive valve spring per docs/research/arch-springs.md §3.3."""
    return SpringSpec(
        name=name,
        outer_diameter=1.45 * IN,
        free_length=2.10 * IN,
        solid_height=1.10 * IN,
        rate_n_per_m=283.0 * 4.4482216152605 / IN,
        preload_n=145.0 * 4.4482216152605,
        max_temp_c=121.0,
    )


@dataclass(frozen=True)
class Member:
    """One length of angle along an axis. ``heel`` is the corner where the legs' outside faces
    meet, at the member's start; ``legs`` says which way each leg runs from it, along the two
    other axes in x, y, z order (+1 or −1). Each leg's thickness lies toward the other leg."""

    name: str
    role: str  # what it does in the frame: its members are sized and counted together
    section: Angle
    heel: tuple[float, float, float]
    axis: Axis
    length: float
    legs: tuple[int, int]

    @property
    def weight(self) -> float:
        """kg"""
        return self.section.weight * self.length

    def _block(self, reach: tuple[float, float]) -> bd.Part:
        """A block from the heel: so far along each of the two leg axes, the member's length
        along its own."""
        low, high = list(self.heel), list(self.heel)
        high[_ALONG[self.axis]] += self.length
        for index, sign, far in zip(_ACROSS[self.axis], self.legs, reach, strict=True):
            ends = sorted((self.heel[index], self.heel[index] + sign * far))
            low[index], high[index] = ends
        return box((low[0], low[1], low[2]), (high[0], high[1], high[2]))

    @property
    def solid(self) -> bd.Part:
        leg, t = self.section.leg, self.section.thickness
        # One leg whole; the other from where the first one's thickness ends
        first = self._block((leg, t))
        second = bd.Pos(*self._offset(t)) * self._stub(leg - t, t)
        out = first + second
        assert isinstance(out, bd.Part)
        return out

    def _offset(self, t: float) -> tuple[float, float, float]:
        """The second leg starts the first leg's thickness along its own axis (mm)."""
        shift = [0.0, 0.0, 0.0]
        shift[_ACROSS[self.axis][1]] = self.legs[1] * t * MM
        return shift[0], shift[1], shift[2]

    def _stub(self, far: float, t: float) -> bd.Part:
        return self._block((t, far))


@dataclass(frozen=True)
class Diagonal:
    """One length of angle laid aslant on a flat face square to y: a door's brace. ``start``
    and ``end`` are the ends of its centre line on the face, as (x, z); one leg lies flat on
    the face at ``y``, centred on that line, and the other stands off it along y toward
    ``off`` (+1 or −1), down one edge. The solid is cut off by the box ``within``, the
    rectangle the brace is welded into, so its ends are mitred to what it meets. Its length,
    and so its weight, are the centre line's."""

    name: str
    role: str
    section: Angle
    start: tuple[float, float]
    end: tuple[float, float]
    y: float
    off: int
    within: tuple[tuple[float, float], tuple[float, float]]  # (x, z) low and high

    @property
    def length(self) -> float:
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])

    @property
    def weight(self) -> float:
        """kg"""
        return self.section.weight * self.length

    @property
    def solid(self) -> bd.Part:
        leg, t = self.section.leg, self.section.thickness
        dx, dz = self.end[0] - self.start[0], self.end[1] - self.start[1]
        # Drawn along its own length with the face as the ground, a little over-long, then
        # turned onto the face: the brace's width lies in the face, its standing leg off it
        reach = self.length + 2 * leg
        flat = box((-leg, -leg / 2, 0.0), (reach - leg, leg / 2, t))
        standing = box((-leg, -leg / 2, t), (reach - leg, -leg / 2 + t, leg))
        along = bd.Vector(dx, 0.0, dz).normalized()
        plane = bd.Plane(
            origin=(self.start[0] * MM, self.y * MM, self.start[1] * MM),
            x_dir=(along.X, along.Y, along.Z),
            z_dir=(0.0, float(self.off), 0.0),
        )
        (x0, z0), (x1, z1) = self.within
        y0, y1 = sorted((self.y, self.y + self.off * leg))
        out = (plane.location * (flat + standing)) & box((x0, y0, z0), (x1, y1, z1))
        assert isinstance(out, bd.Part)
        return out


def _axis_vec(axis: Axis) -> tuple[float, float, float]:
    return (1.0, 0.0, 0.0) if axis == "x" else ((0.0, 1.0, 0.0) if axis == "y" else (0.0, 0.0, 1.0))


@dataclass(frozen=True)
class ChannelMember:
    """One length of C-channel along ``axis``. ``heel`` is the back-of-web midpoint at the start;
    flanges point along ``web_axis`` in direction ``facing`` (+1 or -1)."""

    name: str
    role: str
    section: Channel
    heel: tuple[float, float, float]
    axis: Axis
    length: float
    web_axis: Axis
    facing: Literal[-1, 1]

    def __post_init__(self) -> None:
        if self.web_axis == self.axis:
            raise ValueError("web_axis must be perpendicular to axis")

    @property
    def weight(self) -> float:
        return self.section.weight * self.length

    def _span_box(self, web_lo: float, web_hi: float, depth_lo: float, depth_hi: float) -> bd.Part:
        along_i = _ALONG[self.axis]
        web_i = _ALONG[self.web_axis]
        depth_i = next(i for i in (0, 1, 2) if i not in (along_i, web_i))
        lo = list(self.heel)
        hi = list(self.heel)
        hi[along_i] = self.heel[along_i] + self.length
        w0, w1 = sorted((self.heel[web_i] + web_lo, self.heel[web_i] + web_hi))
        lo[web_i], hi[web_i] = w0, w1
        lo[depth_i], hi[depth_i] = self.heel[depth_i] + depth_lo, self.heel[depth_i] + depth_hi
        return box((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]))

    @property
    def solid(self) -> bd.Part:
        s = self.section
        f = float(self.facing)
        hd = s.depth / 2.0
        web = self._span_box(0.0, f * s.web_thickness, -hd, hd)
        f1 = self._span_box(f * s.web_thickness, f * s.flange, hd - s.flange_thickness, hd)
        f2 = self._span_box(f * s.web_thickness, f * s.flange, -hd, -hd + s.flange_thickness)
        out = web + f1 + f2
        assert isinstance(out, bd.Part)
        return out


@dataclass(frozen=True)
class BarMember:
    """One straight length of flat bar from ``low`` to ``high`` along ``axis``."""

    name: str
    role: str
    section: FlatBar
    low: tuple[float, float, float]
    axis: Axis
    length: float
    thickness_axis: Axis

    def __post_init__(self) -> None:
        if self.thickness_axis == self.axis:
            raise ValueError("thickness_axis must be perpendicular to axis")

    @property
    def weight(self) -> float:
        return self.section.weight * self.length

    @property
    def solid(self) -> bd.Part:
        along_i = _ALONG[self.axis]
        t_i = _ALONG[self.thickness_axis]
        w_i = next(i for i in (0, 1, 2) if i not in (along_i, t_i))
        hi = list(self.low)
        hi[along_i] += self.length
        hi[t_i] += self.section.thickness
        hi[w_i] += self.section.width
        return box(self.low, (hi[0], hi[1], hi[2]))


@dataclass(frozen=True)
class TubeMember:
    """Square structural tubing centered at ``center_start`` along ``axis``."""

    name: str
    role: str
    section: SquareTube
    center_start: tuple[float, float, float]
    axis: Axis
    length: float

    @property
    def weight(self) -> float:
        return self.section.weight * self.length

    @property
    def solid(self) -> bd.Part:
        along_i = _ALONG[self.axis]
        hs = self.section.size / 2.0
        hi_in = hs - self.section.thickness
        lo = [c - hs for c in self.center_start]
        hi = [c + hs for c in self.center_start]
        lo[along_i] = self.center_start[along_i]
        hi[along_i] = self.center_start[along_i] + self.length
        outer = box((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]))
        if hi_in <= 1e-4:
            return outer
        lo_in = [c - hi_in for c in self.center_start]
        hi_b = [c + hi_in for c in self.center_start]
        lo_in[along_i] = self.center_start[along_i] - 0.01
        hi_b[along_i] = self.center_start[along_i] + self.length + 0.01
        bore = box((lo_in[0], lo_in[1], lo_in[2]), (hi_b[0], hi_b[1], hi_b[2]))
        return less(outer, bore)


@dataclass(frozen=True)
class IBeamMember:
    """S/W I-beam along ``axis`` centered at ``center_start`` (web vertical when horizontal)."""

    name: str
    role: str
    section: IBeam
    center_start: tuple[float, float, float]
    axis: Axis
    length: float

    @property
    def weight(self) -> float:
        return self.section.weight * self.length

    def _part_box(self, w_lo: float, w_hi: float, d_lo: float, d_hi: float) -> bd.Part:
        along_i = _ALONG[self.axis]
        d_i = 0 if self.axis == "z" else 2  # web depth vertical when horizontal
        w_i = next(i for i in (0, 1, 2) if i not in (along_i, d_i))
        lo = list(self.center_start)
        hi = list(self.center_start)
        hi[along_i] += self.length
        lo[w_i], hi[w_i] = self.center_start[w_i] + w_lo, self.center_start[w_i] + w_hi
        lo[d_i], hi[d_i] = self.center_start[d_i] + d_lo, self.center_start[d_i] + d_hi
        return box((lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2]))

    @property
    def solid(self) -> bd.Part:
        s = self.section
        hd = s.depth / 2.0
        hf = s.flange / 2.0
        ht = s.web_thickness / 2.0
        web = self._part_box(-ht, ht, -hd + s.flange_thickness, hd - s.flange_thickness)
        top_f = self._part_box(-hf, hf, hd - s.flange_thickness, hd)
        bot_f = self._part_box(-hf, hf, -hd, -hd + s.flange_thickness)
        out = web + top_f + bot_f
        assert isinstance(out, bd.Part)
        return out


@dataclass(frozen=True)
class TieRod:
    """A threaded tension rod along ``axis`` with end nuts/washers and optional spring collars."""

    name: str
    role: str
    section: TieRodSpec
    start: tuple[float, float, float]
    axis: Axis
    length: float
    spring: SpringSpec | None = None

    @property
    def weight(self) -> float:
        return self.section.weight * self.length

    @property
    def solid(self) -> bd.Part:
        d = self.section.diameter
        r = d / 2.0
        v = _axis_vec(self.axis)
        shaft = cylinder_at(self.start, v, r, self.length)
        nut_t = max(0.010, 0.8 * d)
        nut_r = max(r * 1.65, 0.012)
        out = shaft
        for frac, shift in ((0.0, 0.0), (1.0, -nut_t)):
            pos = tuple(self.start[i] + (frac * self.length + shift) * v[i] for i in range(3))
            nut = cylinder_at((pos[0], pos[1], pos[2]), v, nut_r, nut_t)
            out = out + nut
        if self.spring is not None:
            sp = self.spring
            sr = sp.outer_diameter / 2.0
            coil_t = min(0.010, sp.free_length / 5.0)
            for end_sign, base_off in ((1.0, nut_t), (-1.0, self.length - nut_t)):
                for k in range(3):
                    off = base_off + end_sign * (0.004 + k * (coil_t + 0.005))
                    if end_sign < 0:
                        off -= coil_t
                    c_pos = tuple(self.start[i] + off * v[i] for i in range(3))
                    coil = cylinder_at((c_pos[0], c_pos[1], c_pos[2]), v, sr, coil_t)
                    out = out + coil
        assert isinstance(out, bd.Part)
        return out


@dataclass(frozen=True)
class HoopBand:
    """Circular flat-bar tension band around a round/domed kiln with optional clamping lugs."""

    name: str
    role: str
    section: FlatBar
    center: tuple[float, float, float]  # (cx, cy, z_mid)
    inner_radius: float
    arc_deg: float = 360.0
    start_deg: float = 0.0
    clamping_lugs: bool = False

    @property
    def length(self) -> float:
        return 2.0 * math.pi * self.inner_radius * (self.arc_deg / 360.0)

    @property
    def weight(self) -> float:
        return self.section.weight * self.length

    @property
    def solid(self) -> bd.Part:
        cx, cy, cz = self.center
        hw = self.section.width / 2.0
        r_in = self.inner_radius
        r_out = r_in + self.section.thickness
        band = bd.Pos(cx * MM, cy * MM, 0.0) * revolve_profile(
            [(r_in, cz - hw), (r_out, cz - hw), (r_out, cz + hw), (r_in, cz + hw)],
            angle_deg=self.arc_deg,
            start_deg=self.start_deg,
        )
        if self.clamping_lugs and self.arc_deg < 359.0:
            lug_len = 0.035
            lug_t = max(self.section.thickness, 0.008)
            for ang, sign in ((self.start_deg, 1.0), (self.start_deg + self.arc_deg, -1.0)):
                y0, y1 = (0.0, lug_t) if sign > 0 else (-lug_t, 0.0)
                lug = (
                    bd.Pos(cx * MM, cy * MM, 0.0)
                    * bd.Rot(0, 0, ang)
                    * box(
                        (r_out - 0.5 * self.section.thickness, y0, cz - hw),
                        (r_out + lug_len, y1, cz + hw),
                    )
                )
                band = band + lug
            assert isinstance(band, bd.Part)
        return band


@dataclass(frozen=True)
class TrackRail:
    """Inverted angle-iron floor rail (apex up) for car kilns, with base flange at ``start[2]``."""

    name: str
    role: str
    section: Angle
    start: tuple[float, float, float]
    axis: Literal["x", "y"]
    length: float

    @property
    def weight(self) -> float:
        return self.section.weight * self.length

    @property
    def solid(self) -> bd.Part:
        leg = self.section.leg
        t = self.section.thickness
        apex = leg / math.sqrt(2.0)
        pts = [
            (-apex, t),
            (-apex + t / math.sqrt(2.0), t),
            (0.0, apex + t - t / math.sqrt(2.0)),
            (apex - t / math.sqrt(2.0), t),
            (apex, t),
            (0.0, apex + t),
        ]
        if self.axis == "y":
            rail_v = bd.Pos(self.start[0] * MM, 0.0, self.start[2] * MM) * profile(
                pts, self.start[1], self.start[1] + self.length
            )
            plate = box(
                (self.start[0] - apex, self.start[1], self.start[2]),
                (self.start[0] + apex, self.start[1] + self.length, self.start[2] + t),
            )
        else:
            # Extrude along x: rotate y-profile 90° around z and shift
            rail_v = (
                bd.Pos(0.0, self.start[1] * MM, self.start[2] * MM)
                * bd.Rot(0, 0, -90)
                * profile(pts, self.start[0], self.start[0] + self.length)
            )
            plate = box(
                (self.start[0], self.start[1] - apex, self.start[2]),
                (self.start[0] + self.length, self.start[1] + apex, self.start[2] + t),
            )
        out = plate + rail_v
        assert isinstance(out, bd.Part)
        return out


type Steel = (
    Member
    | Diagonal
    | ChannelMember
    | BarMember
    | TubeMember
    | IBeamMember
    | TieRod
    | HoopBand
    | TrackRail
)


def weight(members: tuple[Steel, ...]) -> float:
    """kg of steel in a set of members."""
    return sum(m.weight for m in members)
