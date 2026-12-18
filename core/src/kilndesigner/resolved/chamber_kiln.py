"""Multi-chamber climbing & chamber-style kilns, laid brick by brick (Design 3).

Supports Olsen's 3-chamber gas climbing kiln (p. 224), Kitade Tojilo's 2-chamber stepped wood
kiln with transverse sloped firebox (pp. 202-203, Fig. 8-11), and Blakebrough's Sturt Pottery
pointed-arch sunken-channel chamber kiln (p. 205, Fig. 8-15).

Canonical coordinate frame:
- ``x`` across chamber width (parallel to transverse firebox/channel and vault axis)
- ``+y`` along draft from firebox/chamber 1 through stepped chambers to rear exit flues & chimney
- ``+z`` vertical from chamber 1 main floor top (``z = 0``)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import build123d as bd
from pydantic import Field

from kilndesigner.resolved import laid
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.plumbing import PlumbingConfig
from kilndesigner.resolved.solid import (
    MM,
    KilnPart,
    Solid,
    along_profile,
    box,
    common,
    cylinder_at,
    profile,
)

ARCH_VOUS_TARGET_M = 2.5 * laid.IN
MIN_GAP_FLOOR = 1e-4


class BrickModule(Strict):
    length: Value
    width: Value
    thickness: Value


class ChamberSpec(Strict):
    count: Value
    width: Value
    depth: Value
    height: Value
    wall: Value
    floor_thickness: Value
    step_rise: Value
    material: Value
    floor_material: Value


class VaultSpec(Strict):
    shape: Value  # "circular" | "pointed"
    rise: Value
    thickness: Value
    material: Value
    overcoat_thickness: Value | None = None
    overcoat_material: Value | None = None


class ChamberFirebox(Strict):
    mode: Value  # "gas-burners" | "transverse-sloped" | "sunken-channel" | "dogi-dome"
    depth: Value
    above_grate: Value
    below_grate: Value
    wall: Value
    material: Value
    dome_material: Value | None = None
    width: Value | None = None
    stoke_count: Value | None = None
    dome_rise: Value | None = None
    band_height: Value | None = None
    roof_angle: Value | None = None
    roof_back_height: Value | None = None
    air_count: Value | None = None
    air_width: Value | None = None
    air_height: Value | None = None
    inlet_count: Value | None = None
    inlet_width: Value | None = None
    inlet_height: Value | None = None
    trough_length: Value | None = None
    riser_height: Value | None = None
    stoke_width: Value | None = None
    stoke_height: Value | None = None
    stoke_z: Value | None = None
    grate_bar_width: Value | None = None
    grate_bar_thickness: Value | None = None
    grate_pitch: Value | None = None
    grate_material: Value | None = None


class ChamberBurners(Strict):
    model: Value
    fuel: Value
    count: Value
    input_each: Value
    pressure: Value
    air_ratio: Value
    port_width: Value
    port_height: Value
    bagwall_height: Value
    bagwall_thickness: Value


class ChamberDoor(Strict):
    side: Value  # "left" | "right" | "both"
    shape: Value  # "arched" | "rectangular"
    width: Value
    height: Value
    spy_shape: Value  # "circular" | "oval"
    spy_width: Value
    spy_height: Value
    spy_z: Value | None = None
    material: Value


class ChamberPartitions(Strict):
    flue_count: Value
    flue_width: Value
    flue_height: Value


class ChamberExit(Strict):
    count: Value
    width: Value
    height: Value


class ChamberChimney(Strict):
    width: Value
    depth: Value
    height: Value  # height above last chamber floor
    wall: Value
    material: Value
    damper_thickness: Value
    damper_material: Value
    shape: Value | None = None  # "square" | "round" | "pipe-on-stack"
    base_width: Value | None = None
    pipe_diameter: Value | None = None
    pipe_wall: Value | None = None
    pipe_height: Value | None = None


class ChamberSetting(Strict):
    shelf_width: Value
    shelf_depth: Value
    shelf_thickness: Value
    tiers: Value
    post_size: Value


class ChamberShell(Strict):
    brick_emissivity: Value


class ChamberFire(Strict):
    mode: Value  # "wood" | "gas"
    moisture: Value
    heating_value: Value
    air_ratio: Value
    reducing_ratio: Value
    reduce_from: Value
    climb: Value


class ChamberPrinted(Strict):
    chamber_volume: Value | None = None
    gas_input: Value | None = None
    slope: Value | None = None
    chimney_width: Value | None = None


class ChamberKiln(Resolved):
    """Brick-by-brick multi-chamber / climbing / sloped-firebox / sunken-channel chamber kiln."""

    kind: Literal["chamber-kiln"]
    brick: BrickModule
    chambers: ChamberSpec
    arch: VaultSpec
    firebox: ChamberFirebox
    burners: ChamberBurners | None = None
    door: ChamberDoor
    partitions: ChamberPartitions
    exit: ChamberExit
    chimney: ChamberChimney
    setting: ChamberSetting
    shell: ChamberShell
    fire: ChamberFire
    load: Load
    site: Site
    rating: Rating
    plumbing: PlumbingConfig | None = None
    printed: ChamberPrinted = Field(default_factory=ChamberPrinted)


@dataclass(frozen=True)
class VaultCurve:
    """Circular or Gothic two-center pointed vault across ``0..span`` above ``springing``."""

    shape: Literal["circular", "pointed"]
    span: float
    springing: float
    rise: float

    @property
    def _pointed_center(self) -> tuple[float, float, float]:
        span, r = self.span, self.rise
        uc = max(0.80 * span, 0.55 * span + 0.5 * r)
        zc = (r * r + (span / 2) ** 2 - span * uc) / (2.0 * r)
        radius = math.hypot(uc, zc)
        return uc, zc, radius

    @property
    def _circular_center(self) -> tuple[float, float]:
        r_arc = (self.span**2 / 4.0 + self.rise**2) / (2.0 * self.rise)
        half = math.asin(min(self.span / (2.0 * r_arc), 1.0))
        return r_arc, half

    @property
    def radius(self) -> float:
        return self._circular_center[0] if self.shape == "circular" else self._pointed_center[2]

    @property
    def segment_area(self) -> float:
        """Cross-sectional area (m²) between springing line and vault intrados."""
        if self.shape == "circular":
            rad, half = self._circular_center
            return rad**2 * (half - math.sin(half) * math.cos(half))
        uc, zc, rad = self._pointed_center
        th0 = math.atan2(-zc, uc)
        th1 = math.atan2(self.rise - zc, uc - self.span / 2.0)
        return 2.0 * (
            -zc * rad * (math.cos(th1) - math.cos(th0))
            + 0.5 * rad**2 * ((th1 - th0) - 0.5 * (math.sin(2.0 * th1) - math.sin(2.0 * th0)))
        )

    def intrados_points(self, y0: float, steps: int = 24) -> list[tuple[float, float]]:
        """Sampled ``(y, z)`` intrados points across ``y0..y0 + span``."""
        if self.shape == "circular":
            rad, half = self._circular_center
            zc = self.springing + self.rise - rad
            ym = y0 + self.span / 2.0
            return [
                (
                    ym + rad * math.sin(-half + 2 * half * i / steps),
                    zc + rad * math.cos(-half + 2 * half * i / steps),
                )
                for i in range(steps + 1)
            ]
        uc, zc, rad = self._pointed_center
        th0 = math.atan2(-zc, uc)
        th1 = math.atan2(self.rise - zc, uc - self.span / 2.0)
        half_n = max(4, steps // 2)
        pts: list[tuple[float, float]] = []
        for i in range(half_n):
            th = th0 + (th1 - th0) * i / half_n
            pts.append((y0 + uc - rad * math.cos(th), self.springing + zc + rad * math.sin(th)))
        pts.append((y0 + self.span / 2.0, self.springing + self.rise))
        for i in range(1, half_n + 1):
            th = th1 - (th1 - th0) * i / half_n
            pts.append(
                (y0 + self.span - uc + rad * math.cos(th), self.springing + zc + rad * math.sin(th))
            )
        return pts

    def ring_polygons(
        self, y0: float, thickness: float, steps: int = 20, offset: float = 0.0
    ) -> list[list[tuple[float, float]]]:
        """Closed ``(y, z)`` polygons for each radial voussoir of ``thickness``."""
        if self.shape == "circular":
            rad, half = self._circular_center
            zc = self.springing + self.rise - rad
            ym = y0 + self.span / 2.0
            n = max(7, steps if steps % 2 == 1 else steps + 1)
            ri = rad + offset
            ro = ri + thickness
            out: list[list[tuple[float, float]]] = []
            for i in range(n):
                t0 = -half + 2 * half * i / n
                t1 = -half + 2 * half * (i + 1) / n
                out.append(
                    [
                        (ym + ri * math.sin(t0), zc + ri * math.cos(t0)),
                        (ym + ri * math.sin(t1), zc + ri * math.cos(t1)),
                        (ym + ro * math.sin(t1), zc + ro * math.cos(t1)),
                        (ym + ro * math.sin(t0), zc + ro * math.cos(t0)),
                    ]
                )
            return out
        uc, zc, rad = self._pointed_center
        ri = rad + offset
        ro = ri + thickness
        th0 = math.atan2(-zc, uc)
        th1 = math.atan2(self.rise - zc, uc - self.span / 2.0)
        half_n = max(5, steps // 2)
        out = []
        for i in range(half_n):
            a0 = th0 + (th1 - th0) * i / half_n
            a1 = th0 + (th1 - th0) * (i + 1) / half_n
            # Keep apex intrados & extrados seam cleanly centered along y0 + span / 2
            y_in_0, z_in_0 = y0 + uc - ri * math.cos(a0), self.springing + zc + ri * math.sin(a0)
            y_in_1 = y0 + self.span / 2.0 if i == half_n - 1 else y0 + uc - ri * math.cos(a1)
            z_in_1 = self.springing + zc + ri * math.sin(a1)
            y_out_0, z_out_0 = y0 + uc - ro * math.cos(a0), self.springing + zc + ro * math.sin(a0)
            y_out_1 = y0 + self.span / 2.0 if i == half_n - 1 else y0 + uc - ro * math.cos(a1)
            z_out_1 = self.springing + zc + ro * math.sin(a1)
            out.append([(y_in_0, z_in_0), (y_in_1, z_in_1), (y_out_1, z_out_1), (y_out_0, z_out_0)])
        for i in range(half_n):
            a0 = th1 - (th1 - th0) * i / half_n
            a1 = th1 - (th1 - th0) * (i + 1) / half_n
            y_in_0 = y0 + self.span / 2.0 if i == 0 else y0 + self.span - uc + ri * math.cos(a0)
            z_in_0 = self.springing + zc + ri * math.sin(a0)
            y_in_1, z_in_1 = (
                y0 + self.span - uc + ri * math.cos(a1),
                self.springing + zc + ri * math.sin(a1),
            )
            y_out_0 = y0 + self.span / 2.0 if i == 0 else y0 + self.span - uc + ro * math.cos(a0)
            z_out_0 = self.springing + zc + ro * math.sin(a0)
            y_out_1, z_out_1 = (
                y0 + self.span - uc + ro * math.cos(a1),
                self.springing + zc + ro * math.sin(a1),
            )
            out.append([(y_in_0, z_in_0), (y_in_1, z_in_1), (y_out_1, z_out_1), (y_out_0, z_out_0)])
        return out


@dataclass(frozen=True)
class ChamberKilnGeometry:
    brick_length: float
    brick_width: float
    brick_thickness: float
    count: int
    width: float
    depth: float
    height: float
    wall: float
    floor_thickness: float
    step_rise: float
    arch_shape: Literal["circular", "pointed"]
    arch_rise: float
    arch_thickness: float
    arch_overcoat_thickness: float
    fb_mode: Literal["gas-burners", "transverse-sloped", "sunken-channel", "dogi-dome"]
    fb_depth: float
    fb_width: float
    fb_stoke_count: int
    fb_dome_rise: float
    fb_band_height: float
    above_grate: float
    below_grate: float
    fb_wall: float
    roof_angle_deg: float
    roof_back_height: float
    air_count: int
    air_width: float
    air_height: float
    inlet_count: int
    inlet_width: float
    inlet_height: float
    trough_length: float
    riser_height: float
    stoke_width: float
    stoke_height: float
    stoke_z: float
    grate_bar_width: float
    grate_bar_thickness: float
    grate_pitch: float
    burner_count: int
    burner_input_w: float
    burner_air_ratio: float
    port_width: float
    port_height: float
    bagwall_height: float
    bagwall_thickness: float
    door_side: Literal["left", "right", "both"]
    door_shape: Literal["arched", "rectangular"]
    door_width: float
    door_height: float
    spy_shape: Literal["circular", "oval"]
    spy_width: float
    spy_height: float
    spy_z: float | None
    part_flue_count: int
    part_flue_width: float
    part_flue_height: float
    exit_count: int
    exit_width: float
    exit_height: float
    chimney_width: float
    chimney_depth: float
    chimney_height: float
    chimney_wall: float
    damper_thickness: float
    chimney_shape: Literal["square", "round", "pipe-on-stack"]
    chimney_base_width: float
    chimney_pipe_diameter: float
    chimney_pipe_wall: float
    chimney_pipe_height: float
    shelf_width: float
    shelf_depth: float
    shelf_thickness: float
    tiers: int
    post_size: float
    fire_mode: Literal["wood", "gas"]

    @classmethod
    def of(cls, kiln: ChamberKiln) -> ChamberKilnGeometry:
        b = kiln.brick
        c, a, fb = kiln.chambers, kiln.arch, kiln.firebox
        d, pt, ex, ch, st = kiln.door, kiln.partitions, kiln.exit, kiln.chimney, kiln.setting
        ash = a.shape.text()
        if ash not in ("circular", "pointed"):
            raise ValueError(f"arch.shape must be 'circular' or 'pointed'; got {ash!r}")
        arch_shape: Literal["circular", "pointed"] = "circular" if ash == "circular" else "pointed"

        fbm = fb.mode.text()
        if fbm not in ("gas-burners", "transverse-sloped", "sunken-channel", "dogi-dome"):
            raise ValueError(
                "firebox.mode must be 'gas-burners', 'transverse-sloped', "
                f"'sunken-channel', or 'dogi-dome'; got {fbm!r}"
            )
        fb_mode: Literal["gas-burners", "transverse-sloped", "sunken-channel", "dogi-dome"] = (
            "gas-burners"
            if fbm == "gas-burners"
            else (
                "transverse-sloped"
                if fbm == "transverse-sloped"
                else ("sunken-channel" if fbm == "sunken-channel" else "dogi-dome")
            )
        )

        csh = ch.shape.text() if ch.shape is not None else "square"
        if csh not in ("square", "round", "pipe-on-stack"):
            raise ValueError(
                f"chimney.shape must be 'square', 'round', or 'pipe-on-stack'; got {csh!r}"
            )
        chimney_shape: Literal["square", "round", "pipe-on-stack"] = (
            "square" if csh == "square" else ("round" if csh == "round" else "pipe-on-stack")
        )

        ds = d.side.text()
        if ds not in ("left", "right", "both"):
            raise ValueError(f"door.side must be 'left', 'right', or 'both'; got {ds!r}")
        door_side: Literal["left", "right", "both"] = (
            "left" if ds == "left" else ("right" if ds == "right" else "both")
        )

        dsh = d.shape.text()
        if dsh not in ("arched", "rectangular"):
            raise ValueError(f"door.shape must be 'arched' or 'rectangular'; got {dsh!r}")
        door_shape: Literal["arched", "rectangular"] = (
            "arched" if dsh == "arched" else "rectangular"
        )

        ssh = d.spy_shape.text()
        if ssh not in ("circular", "oval"):
            raise ValueError(f"door.spy_shape must be 'circular' or 'oval'; got {ssh!r}")
        spy_shape: Literal["circular", "oval"] = "circular" if ssh == "circular" else "oval"

        fm = kiln.fire.mode.text()
        if fm not in ("wood", "gas"):
            raise ValueError(f"fire.mode must be 'wood' or 'gas'; got {fm!r}")
        fire_mode: Literal["wood", "gas"] = "wood" if fm == "wood" else "gas"

        if (a.overcoat_thickness is None) != (a.overcoat_material is None):
            raise ValueError(
                "arch.overcoat_thickness and arch.overcoat_material must both be set or omitted"
            )
        arch_overcoat_thickness = (
            a.overcoat_thickness.metres() if a.overcoat_thickness is not None else 0.0
        )
        if a.overcoat_thickness is not None and arch_overcoat_thickness <= 0.0:
            raise ValueError("arch overcoat thickness must be positive")
        br = kiln.burners
        fb_width = fb.width.metres() if fb.width is not None else c.width.metres()
        fb_stoke_count = (
            fb.stoke_count.count()
            if fb.stoke_count is not None
            else (1 if fb_mode == "dogi-dome" and fb.stoke_width is not None else 0)
        )
        fb_dome_rise = fb.dome_rise.metres() if fb.dome_rise is not None else 0.35 * fb_width
        fb_band_height = fb.band_height.metres() if fb.band_height is not None else 0.0
        g = cls(
            brick_length=b.length.metres(),
            brick_width=b.width.metres(),
            brick_thickness=b.thickness.metres(),
            count=c.count.count(),
            width=c.width.metres(),
            depth=c.depth.metres(),
            height=c.height.metres(),
            wall=c.wall.metres(),
            floor_thickness=c.floor_thickness.metres(),
            step_rise=c.step_rise.metres(),
            arch_shape=arch_shape,
            arch_rise=a.rise.metres(),
            arch_thickness=a.thickness.metres(),
            arch_overcoat_thickness=arch_overcoat_thickness,
            fb_mode=fb_mode,
            fb_depth=fb.depth.metres(),
            fb_width=fb_width,
            fb_stoke_count=fb_stoke_count,
            fb_dome_rise=fb_dome_rise,
            fb_band_height=fb_band_height,
            above_grate=fb.above_grate.metres(),
            below_grate=fb.below_grate.metres(),
            fb_wall=fb.wall.metres(),
            roof_angle_deg=fb.roof_angle.number() if fb.roof_angle is not None else 30.0,
            roof_back_height=fb.roof_back_height.metres()
            if fb.roof_back_height is not None
            else 0.0,
            air_count=fb.air_count.count() if fb.air_count is not None else 0,
            air_width=fb.air_width.metres() if fb.air_width is not None else 0.0,
            air_height=fb.air_height.metres() if fb.air_height is not None else 0.0,
            inlet_count=fb.inlet_count.count() if fb.inlet_count is not None else 0,
            inlet_width=fb.inlet_width.metres() if fb.inlet_width is not None else 0.0,
            inlet_height=fb.inlet_height.metres() if fb.inlet_height is not None else 0.0,
            trough_length=fb.trough_length.metres() if fb.trough_length is not None else 0.0,
            riser_height=fb.riser_height.metres() if fb.riser_height is not None else 0.0,
            stoke_width=fb.stoke_width.metres() if fb.stoke_width is not None else 0.0,
            stoke_height=fb.stoke_height.metres() if fb.stoke_height is not None else 0.0,
            stoke_z=fb.stoke_z.metres() if fb.stoke_z is not None else 0.0,
            grate_bar_width=fb.grate_bar_width.metres() if fb.grate_bar_width is not None else 0.05,
            grate_bar_thickness=fb.grate_bar_thickness.metres()
            if fb.grate_bar_thickness is not None
            else 0.05,
            grate_pitch=fb.grate_pitch.metres() if fb.grate_pitch is not None else 0.15,
            burner_count=br.count.count() if br is not None else 0,
            burner_input_w=(
                br.input_each.quantity("[power]").to("W").magnitude if br is not None else 0.0
            ),
            burner_air_ratio=br.air_ratio.number() if br is not None else 1.1,
            port_width=br.port_width.metres() if br is not None else 0.0,
            port_height=br.port_height.metres() if br is not None else 0.0,
            bagwall_height=br.bagwall_height.metres() if br is not None else 0.0,
            bagwall_thickness=br.bagwall_thickness.metres() if br is not None else 0.0,
            door_side=door_side,
            door_shape=door_shape,
            door_width=d.width.metres(),
            door_height=d.height.metres(),
            spy_shape=spy_shape,
            spy_width=d.spy_width.metres(),
            spy_height=d.spy_height.metres(),
            spy_z=d.spy_z.metres() if d.spy_z is not None else None,
            part_flue_count=pt.flue_count.count(),
            part_flue_width=pt.flue_width.metres(),
            part_flue_height=pt.flue_height.metres(),
            exit_count=ex.count.count(),
            exit_width=ex.width.metres(),
            exit_height=ex.height.metres(),
            chimney_width=ch.width.metres(),
            chimney_depth=ch.depth.metres(),
            chimney_height=ch.height.metres(),
            chimney_wall=ch.wall.metres(),
            damper_thickness=ch.damper_thickness.metres(),
            chimney_shape=chimney_shape,
            chimney_base_width=(
                ch.base_width.metres()
                if ch.base_width is not None
                else ch.width.metres() + 2.0 * ch.wall.metres()
            ),
            chimney_pipe_diameter=ch.pipe_diameter.metres()
            if ch.pipe_diameter is not None
            else 0.0,
            chimney_pipe_wall=ch.pipe_wall.metres() if ch.pipe_wall is not None else 0.0,
            chimney_pipe_height=ch.pipe_height.metres() if ch.pipe_height is not None else 0.0,
            shelf_width=st.shelf_width.metres(),
            shelf_depth=st.shelf_depth.metres(),
            shelf_thickness=st.shelf_thickness.metres(),
            tiers=st.tiers.count(),
            post_size=st.post_size.metres(),
            fire_mode=fire_mode,
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        if min(self.brick_length, self.brick_width, self.brick_thickness) <= 0:
            raise ValueError("brick module dimensions must be positive")
        if (
            self.count < 1
            or min(self.width, self.depth, self.height, self.wall, self.floor_thickness) <= 0
        ):
            raise ValueError("chamber count and core dimensions must be positive")
        if self.step_rise < 0 or (self.count > 1 and self.step_rise <= 0):
            raise ValueError("multi-chamber climbing kiln requires positive step_rise")
        if min(self.arch_rise, self.arch_thickness) <= 0:
            raise ValueError("arch rise and thickness must be positive")
        if self.fb_mode == "gas-burners":
            if self.burner_count < 2 or self.burner_input_w <= 0:
                raise ValueError("gas-burners mode requires positive burner count and input")
            if (
                min(self.port_width, self.port_height, self.bagwall_height, self.bagwall_thickness)
                <= 0
            ):
                raise ValueError("gas-burners mode requires positive burner port and bagwall sizes")
            if self.bagwall_thickness >= self.depth * 0.4 or self.port_width >= self.depth * 0.6:
                raise ValueError("burner port and bagwall must fit inside chamber front")
        else:
            if min(self.fb_depth, self.fb_wall, self.inlet_width, self.inlet_height) <= 0:
                raise ValueError("wood firebox mode requires positive firebox and inlet dimensions")
            if self.inlet_count < 1 or self.inlet_count * self.inlet_width >= self.width:
                raise ValueError("inlet flues must fit across chamber width")
            if self.grate_bar_width <= 0 or self.grate_bar_width >= self.grate_pitch:
                raise ValueError("grate bar width must be smaller than grate pitch")
            if self.fb_mode == "transverse-sloped":
                if (
                    min(
                        self.below_grate,
                        self.roof_back_height,
                        self.riser_height,
                        self.trough_length,
                    )
                    <= 0
                ):
                    raise ValueError(
                        "transverse-sloped firebox requires pit, sloped roof, trough & riser"
                    )
                if not 5.0 <= self.roof_angle_deg <= 60.0:
                    raise ValueError("transverse-sloped roof angle must lie in 5..60 deg")
                if self.trough_length >= self.depth - 0.10:
                    raise ValueError("chamber 1 trough must leave room for main floor")
                if self.air_count < 1 or self.air_count * self.air_width >= self.width:
                    raise ValueError("front air holes must fit across firebox width")
            elif self.fb_mode == "dogi-dome":
                if (
                    min(self.below_grate, self.above_grate, self.fb_dome_rise) <= 0
                    or not 0 < self.fb_width <= self.width + laid.HAIR
                ):
                    raise ValueError(
                        "dogi-dome firebox requires positive pit, wall height, dome rise, "
                        "and width fitting chamber"
                    )
                if self.inlet_count * self.inlet_width >= self.fb_width:
                    raise ValueError("inlet flues must fit inside firebox width")
                if self.air_count > 0 and (
                    min(self.air_width, self.air_height) <= 0
                    or self.air_count * self.air_width >= self.fb_width
                ):
                    raise ValueError("firebox front air holes must fit inside firebox width")
                if self.fb_stoke_count > 0 and (
                    min(self.stoke_width, self.stoke_height) <= 0
                    or self.fb_stoke_count * self.stoke_width >= self.fb_width
                ):
                    raise ValueError("firebox front stoke holes must fit inside firebox width")
            else:
                if (
                    self.fb_depth >= self.depth - 0.10
                    or min(self.above_grate, self.below_grate) <= 0
                ):
                    raise ValueError("sunken-channel firebox must fit in chamber 1 front floor")
        if self.chimney_shape == "pipe-on-stack" and (
            min(self.chimney_pipe_diameter, self.chimney_pipe_wall, self.chimney_pipe_height) <= 0
            or self.chimney_pipe_height >= self.chimney_height - laid.HAIR
        ):
            raise ValueError("pipe-on-stack chimney requires positive pipe sizes below top")
        if (
            not 0 < self.door_width < self.depth - laid.HAIR
            or not 0 < self.door_height <= self.height
        ):
            raise ValueError("side door must fit inside gable wall below springing")
        if min(self.spy_width, self.spy_height) <= 0:
            raise ValueError("spy hole dimensions must be positive")
        if self.spy_z is not None and (
            self.spy_z <= 0.05 or self.spy_z >= self.height + self.arch_rise - 0.05
        ):
            raise ValueError("explicit spy_z must lie inside gable height below crown")
        if self.part_flue_count < 1 or min(self.part_flue_width, self.part_flue_height) <= 0:
            raise ValueError("partition flue dimensions must be positive")
        if self.part_flue_count * self.part_flue_width >= self.width:
            raise ValueError("partition flues must fit across chamber width")
        if self.exit_count < 1 or min(self.exit_width, self.exit_height) <= 0:
            raise ValueError("exit flue dimensions must be positive")
        if (
            self.exit_count * self.exit_width
            > min(
                self.width,
                self.chimney_base_width
                if self.chimney_shape in ("round", "pipe-on-stack")
                else self.chimney_width,
            )
            + laid.HAIR
            or self.exit_height > self.height
        ):
            raise ValueError("exit flues must fit inside rear chamber back wall and chimney")
        if (
            min(self.chimney_width, self.chimney_depth, self.chimney_wall, self.damper_thickness)
            <= 0
        ):
            raise ValueError("chimney dimensions and damper thickness must be positive")
        if self.chimney_height <= self.exit_height + laid.HAIR:
            raise ValueError("chimney height must exceed exit flue height")
        if (
            self.tiers < 1
            or min(self.shelf_width, self.shelf_depth, self.shelf_thickness, self.post_size) <= 0
        ):
            raise ValueError("setting shelves and post sizes must be positive")
        if self.shelf_width > self.width + laid.HAIR or self.shelf_depth > self.depth + laid.HAIR:
            raise ValueError("setting shelves must fit inside chamber plan")

    @property
    def outside_width(self) -> float:
        return self.width + 2 * self.wall

    def chamber_y0(self, idx: int) -> float:
        return idx * (self.depth + self.wall)

    def chamber_y1(self, idx: int) -> float:
        return self.chamber_y0(idx) + self.depth

    def chamber_z(self, idx: int) -> float:
        return idx * self.step_rise

    def chamber_crown(self, idx: int) -> float:
        return self.chamber_z(idx) + self.height + self.arch_rise

    def vault_curve(self, idx: int) -> VaultCurve:
        return VaultCurve(
            self.arch_shape, self.depth, self.chamber_z(idx) + self.height, self.arch_rise
        )

    @property
    def single_chamber_volume(self) -> float:
        return (self.height * self.depth + self.vault_curve(0).segment_area) * self.width

    @property
    def total_chamber_volume(self) -> float:
        return self.count * self.single_chamber_volume

    @property
    def foundation_z(self) -> float:
        if self.fb_mode == "transverse-sloped":
            return -self.riser_height - self.below_grate - self.floor_thickness
        if self.fb_mode == "dogi-dome":
            return -self.below_grate - self.floor_thickness
        if self.fb_mode == "sunken-channel":
            return -(self.above_grate + self.below_grate) - self.floor_thickness
        return -self.floor_thickness

    @property
    def grate_z(self) -> float:
        if self.fb_mode == "transverse-sloped":
            return -self.riser_height
        return 0.0

    @property
    def pit_floor_z(self) -> float:
        if self.fb_mode == "transverse-sloped":
            return -self.riser_height - self.below_grate
        if self.fb_mode == "dogi-dome":
            return -self.below_grate
        if self.fb_mode == "sunken-channel":
            return -(self.above_grate + self.below_grate)
        return 0.0

    @property
    def firebox_front_y(self) -> float:
        if self.fb_mode in ("transverse-sloped", "dogi-dome"):
            return -self.wall - self.fb_depth - self.fb_wall
        return -self.wall

    @property
    def back_wall_y1(self) -> float:
        return self.chamber_y1(self.count - 1) + self.wall

    @property
    def chimney_y0(self) -> float:
        return self.back_wall_y1

    @property
    def chimney_y1(self) -> float:
        if self.chimney_shape in ("round", "pipe-on-stack"):
            return (
                self.chimney_y0
                + max(self.chimney_base_width, self.chimney_width + 2.0 * self.chimney_wall)
                - self.chimney_wall
            )
        return self.chimney_y0 + self.chimney_depth

    @property
    def chimney_back_y(self) -> float:
        if self.chimney_shape in ("round", "pipe-on-stack"):
            return self.chimney_y0 + max(
                self.chimney_base_width, self.chimney_width + 2.0 * self.chimney_wall
            )
        return self.chimney_y1 + self.chimney_wall

    @property
    def overall_length(self) -> float:
        return self.chimney_back_y - self.firebox_front_y

    @property
    def chimney_area(self) -> float:
        if self.chimney_shape == "round":
            return math.pi * (self.chimney_width / 2.0) ** 2
        if self.chimney_shape == "pipe-on-stack":
            return math.pi * (self.chimney_pipe_diameter / 2.0) ** 2
        return self.chimney_width * self.chimney_depth

    @property
    def exit_area(self) -> float:
        return self.exit_count * self.exit_width * self.exit_height

    @property
    def inlet_area(self) -> float:
        if self.fb_mode == "gas-burners":
            return self.burner_count * self.port_width * self.port_height
        return self.inlet_count * self.inlet_width * self.inlet_height

    @property
    def top_z(self) -> float:
        last_z = self.chamber_z(self.count - 1)
        return max(
            self.chamber_crown(self.count - 1) + self.arch_thickness + self.arch_overcoat_thickness,
            last_z + self.chimney_height,
        )


ChamberKilnSolid = Solid[ChamberKilnGeometry]


def _evenly_spaced_centers(span: float, count: int, item_width: float) -> list[float]:
    margin = max(0.06, 0.5 * (span - count * item_width) / (count + 1))
    pitch = (span - 2.0 * margin - count * item_width) / max(1, count - 1) if count > 1 else 0.0
    if count == 1:
        return [0.0]
    start = -span / 2.0 + margin + 0.5 * item_width
    return [start + i * (item_width + pitch) for i in range(count)]


def _arch_envelope(g: ChamberKilnGeometry, idx: int) -> bd.Part:
    """Closed solid enclosing vault intrados-to-extrados for clean partition & wall trimming."""
    vc = g.vault_curve(idx)
    y0 = g.chamber_y0(idx)
    total_arch = g.arch_thickness + g.arch_overcoat_thickness
    polys = vc.ring_polygons(y0, total_arch, steps=20)
    pts: list[tuple[float, float]] = [(y0, vc.springing)]
    for poly in polys:
        pts.append(poly[3])
    pts.append(polys[-1][2])
    pts.append((y0 + g.depth, vc.springing))
    raw = along_profile(pts, -g.outside_width / 2 - 0.02, g.outside_width / 2 + 0.02)
    y_min = y0 - (g.wall if idx == 0 else 0.48 * g.wall)
    y_max = y0 + g.depth + (g.wall if idx == g.count - 1 else 0.48 * g.wall)
    return common(
        raw,
        box(
            (-g.outside_width / 2 - 0.03, y_min, vc.springing - 0.02),
            (
                g.outside_width / 2 + 0.03,
                y_max,
                vc.springing + g.arch_rise + total_arch + 0.05,
            ),
        ),
    )


def _firebox_and_floor_parts(kiln: ChamberKiln, g: ChamberKilnGeometry) -> list[KilnPart]:
    """Stepped chamber floors, plus wood sloped firebox / sunken channel / gas bagwalls."""
    parts: list[KilnPart] = []
    fl_mat = kiln.chambers.floor_material.text()
    fb_mat = kiln.firebox.material.text()
    gr_mat = kiln.firebox.grate_material.text() if kiln.firebox.grate_material else fl_mat
    hw = g.outside_width / 2
    hi = g.width / 2

    # Chamber 1 floor + chambers 2..N stepped plinths (inside [-hi, hi] to clear side walls)
    plinth_l = 2.0 * g.brick_length
    plinth_h = 2.0 * g.brick_thickness
    for idx in range(g.count):
        y0 = g.chamber_y0(idx)
        y1 = g.chamber_y1(idx)
        fz = g.chamber_z(idx)
        if idx == 0 and g.fb_mode == "transverse-sloped":
            # Front 7 in trough at -riser_height, then riser up to main floor z=0
            t_end = y0 + g.trough_length
            parts.extend(
                laid.coursed_wall_parts(
                    "ch1 trough floor",
                    "floor",
                    fl_mat,
                    (-hi, y0, g.foundation_z),
                    (hi, t_end, g.grate_z),
                    "x",
                    brick_length=plinth_l,
                    course_height=plinth_h,
                )
            )
            parts.extend(
                laid.coursed_wall_parts(
                    "ch1 main floor",
                    "floor",
                    fl_mat,
                    (-hi, t_end, g.foundation_z),
                    (hi, y1, fz),
                    "x",
                    brick_length=plinth_l,
                    course_height=plinth_h,
                )
            )
        elif idx == 0 and g.fb_mode == "sunken-channel":
            # Sunken firebox channel across [0..fb_depth], z = pit_floor..0; main floor behind
            ch_end = y0 + g.fb_depth
            parts.extend(
                laid.coursed_wall_parts(
                    "channel bottom",
                    "floor",
                    fl_mat,
                    (-hi, y0, g.foundation_z),
                    (hi, ch_end, g.pit_floor_z),
                    "x",
                    brick_length=plinth_l,
                    course_height=plinth_h,
                )
            )
            parts.extend(
                laid.coursed_wall_parts(
                    "ch1 main floor",
                    "floor",
                    fl_mat,
                    (-hi, ch_end, g.foundation_z),
                    (hi, y1, fz),
                    "x",
                    brick_length=plinth_l,
                    course_height=plinth_h,
                )
            )
            # Grate bars wedged at floor level across channel depth along y
            bar_z0 = g.grate_z - g.grate_bar_thickness
            n_bars = max(3, int(g.width // g.grate_pitch))
            for bi in range(n_bars):
                xc = -hi + (bi + 0.5) * g.width / n_bars
                parts.append(
                    KilnPart(
                        f"grate bar {bi + 1}",
                        "grate",
                        gr_mat,
                        box(
                            (xc - g.grate_bar_width / 2, y0, bar_z0),
                            (xc + g.grate_bar_width / 2, ch_end, g.grate_z),
                        ),
                    )
                )
        else:
            parts.extend(
                laid.coursed_wall_parts(
                    f"ch{idx + 1} floor",
                    "floor",
                    fl_mat,
                    (-hi, y0, g.foundation_z),
                    (hi, y1, fz),
                    "x",
                    brick_length=plinth_l,
                    course_height=plinth_h,
                )
            )

    if g.fb_mode == "transverse-sloped":
        # Transverse firebox housing at y in [firebox_front_y .. -wall]
        fb_y0 = -g.wall - g.fb_depth
        fb_f = fb_y0 - g.fb_wall
        tan_a = math.tan(math.radians(g.roof_angle_deg))
        z_back_in = g.grate_z + g.roof_back_height
        z_front_in = z_back_in - g.fb_depth * tan_a
        z_back_out = z_back_in + g.fb_wall
        z_front_out = z_front_in - g.fb_wall * tan_a + g.fb_wall

        # Pit floor slab inside firebox footprint (clears front & end walls cleanly)
        parts.extend(
            laid.coursed_wall_parts(
                "firebox pit floor",
                "floor",
                fl_mat,
                (-hi, fb_y0, g.foundation_z),
                (hi, -g.wall, g.pit_floor_z),
                "x",
                brick_length=plinth_l,
                course_height=plinth_h,
            )
        )
        # Front wall across full outside width with two bottom AIR DRAFT & ASH PIT HOLES
        air_cuts = [
            box(
                (xc - g.air_width / 2, fb_f - 0.02, g.pit_floor_z),
                (xc + g.air_width / 2, fb_y0 + 0.02, g.pit_floor_z + g.air_height),
            )
            for xc in _evenly_spaced_centers(g.width, g.air_count, g.air_width)
        ]
        parts.extend(
            laid.coursed_wall_parts(
                "firebox front wall",
                "firebox",
                fb_mat,
                (-hw, fb_f, g.foundation_z),
                (hw, fb_y0, z_front_in),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=air_cuts,
            )
        )
        # Side end walls closing firebox laterally from fb_y0..-wall (clearing front wall corners)
        roof_poly = [
            (fb_f, z_front_in),
            (-g.wall, z_back_in),
            (-g.wall, z_back_out),
            (fb_f, z_front_out),
        ]
        roof_solid = along_profile(roof_poly, -hw, hw)
        slope_cut = along_profile(
            [
                (fb_f - 0.02, z_front_in - 0.02 * tan_a),
                (-g.wall + 0.02, z_back_in + 0.02 * tan_a),
                (-g.wall + 0.02, z_back_out + 1.0),
                (fb_f - 0.02, z_back_out + 1.0),
            ],
            -hw - 0.02,
            hw + 0.02,
        )
        syc = 0.5 * (fb_y0 + (-g.wall))
        sz0 = g.grate_z + g.stoke_z
        stoke_cut = box(
            (-hw - 0.02, syc - g.stoke_width / 2, sz0),
            (hw + 0.02, syc + g.stoke_width / 2, sz0 + g.stoke_height),
        )
        for tag, sx0, sx1 in (("left", -hw, -hi), ("right", hi, hw)):
            parts.extend(
                laid.coursed_wall_parts(
                    f"firebox {tag} wall",
                    "firebox",
                    fb_mat,
                    (sx0, fb_y0, g.foundation_z),
                    (sx1, -g.wall, z_back_in),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                    cutters=(roof_solid, slope_cut, stoke_cut),
                )
            )
            parts.append(
                KilnPart(
                    f"firebox {tag} stoke plug",
                    "plug",
                    fb_mat,
                    box(
                        (sx0, syc - g.stoke_width / 2, sz0),
                        (sx1, syc + g.stoke_width / 2, sz0 + g.stoke_height),
                    ),
                )
            )
        # Sloped roof bridging across firebox depth onto chamber 1 front wall
        parts.append(KilnPart("firebox sloped roof", "firebox", fb_mat, roof_solid))
        # Grate bars spanning front-to-back along y across entire chamber width
        n_bars = max(4, int(g.width // g.grate_pitch))
        for bi in range(n_bars):
            xc = -hi + (bi + 0.5) * g.width / n_bars
            parts.append(
                KilnPart(
                    f"grate bar {bi + 1}",
                    "grate",
                    gr_mat,
                    box(
                        (xc - g.grate_bar_width / 2, fb_y0, g.grate_z),
                        (xc + g.grate_bar_width / 2, -g.wall, g.grate_z + g.grate_bar_thickness),
                    ),
                )
            )

    if g.fb_mode == "dogi-dome":
        # Domed/vaulted front main firebox centered at x=0, y in [firebox_front_y .. -wall]
        fb_hi = g.fb_width / 2
        fb_hw = fb_hi + g.fb_wall
        fb_y0 = -g.wall - g.fb_depth
        fb_f = fb_y0 - g.fb_wall
        fb_z_spr = g.grate_z + g.above_grate
        fb_curve = VaultCurve("circular", g.fb_width, fb_z_spr, g.fb_dome_rise)
        fb_polys = fb_curve.ring_polygons(-fb_hi, g.fb_wall, steps=12)

        parts.extend(
            laid.coursed_wall_parts(
                "firebox pit floor",
                "floor",
                fl_mat,
                (-fb_hi, fb_y0, g.foundation_z),
                (fb_hi, -g.wall, g.pit_floor_z),
                "x",
                brick_length=plinth_l,
                course_height=plinth_h,
            )
        )
        fb_front_cuts: list[bd.Part] = []
        if g.air_count > 0:
            for xc in _evenly_spaced_centers(g.fb_width, g.air_count, g.air_width):
                fb_front_cuts.append(
                    box(
                        (xc - g.air_width / 2, fb_f - 0.02, g.pit_floor_z),
                        (xc + g.air_width / 2, fb_y0 + 0.02, g.pit_floor_z + g.air_height),
                    )
                )
        if g.fb_stoke_count > 0 and g.stoke_width > 0:
            sz0 = g.grate_z + g.stoke_z
            for s_idx, xc in enumerate(
                _evenly_spaced_centers(g.fb_width, g.fb_stoke_count, g.stoke_width), start=1
            ):
                fb_front_cuts.append(
                    box(
                        (xc - g.stoke_width / 2, fb_f - 0.02, sz0),
                        (xc + g.stoke_width / 2, fb_y0 + 0.02, sz0 + g.stoke_height),
                    )
                )
                parts.append(
                    KilnPart(
                        f"firebox stoke plug {s_idx}",
                        "plug",
                        fb_mat,
                        box(
                            (xc - g.stoke_width / 2, fb_f, sz0),
                            (xc + g.stoke_width / 2, fb_y0, sz0 + g.stoke_height),
                        ),
                    )
                )
        gable_in_pts = [poly[0] for poly in fb_polys] + [fb_polys[-1][1]]
        fb_gable_mask = profile(
            [(-fb_hw, g.foundation_z), *gable_in_pts, (fb_hw, g.foundation_z)],
            fb_f - 0.01,
            fb_y0 + 0.01,
        )
        parts.extend(
            laid.coursed_wall_parts(
                "firebox front wall",
                "firebox",
                fb_mat,
                (-fb_hw, fb_f, g.foundation_z),
                (fb_hw, fb_y0, fb_z_spr + g.fb_dome_rise),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                mask=fb_gable_mask,
                cutters=fb_front_cuts,
            )
        )
        for tag, sx0, sx1 in (("left", -fb_hw, -fb_hi), ("right", fb_hi, fb_hw)):
            parts.extend(
                laid.coursed_wall_parts(
                    f"firebox {tag} wall",
                    "firebox",
                    fb_mat,
                    (sx0, fb_y0, g.foundation_z),
                    (sx1, -g.wall, fb_z_spr),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                    stagger=1,
                )
            )
        fb_dome_mat = (
            kiln.firebox.dome_material.text() if kiln.firebox.dome_material is not None else fb_mat
        )
        for v_i, poly in enumerate(fb_polys, start=1):
            parts.append(
                KilnPart(
                    f"firebox arch v{v_i}",
                    "firebox",
                    fb_dome_mat,
                    profile(poly, fb_f, -g.wall),
                )
            )
        if g.fb_band_height > 0:
            bt = 0.012
            bz0 = max(g.foundation_z, fb_z_spr - g.fb_band_height)
            parts.append(
                KilnPart(
                    "firebox band front",
                    "steel",
                    "carbon steel",
                    box((-fb_hw - bt, fb_f - bt, bz0), (fb_hw + bt, fb_f, fb_z_spr)),
                )
            )
            for tag, x0, x1 in (("left", -fb_hw - bt, -fb_hw), ("right", fb_hw, fb_hw + bt)):
                parts.append(
                    KilnPart(
                        f"firebox band {tag}",
                        "steel",
                        "carbon steel",
                        box((x0, fb_f, bz0), (x1, -g.wall, fb_z_spr)),
                    )
                )
        n_bars = max(4, int(g.fb_width // g.grate_pitch))
        for bi in range(n_bars):
            xc = -fb_hi + (bi + 0.5) * g.fb_width / n_bars
            parts.append(
                KilnPart(
                    f"grate bar {bi + 1}",
                    "grate",
                    gr_mat,
                    box(
                        (xc - g.grate_bar_width / 2, fb_y0, g.grate_z),
                        (xc + g.grate_bar_width / 2, -g.wall, g.grate_z + g.grate_bar_thickness),
                    ),
                )
            )

    if g.fb_mode == "gas-burners":
        # Low internal bagwalls behind left & right burner firing alleys in each chamber
        b_y1 = g.port_width + 0.06 + g.bagwall_thickness
        b_span = 0.22 * g.width
        for idx in range(g.count):
            cy0 = g.chamber_y0(idx)
            cz = g.chamber_z(idx)
            for tag, x0, x1 in (("left", -hi, -hi + b_span), ("right", hi - b_span, hi)):
                parts.extend(
                    laid.coursed_wall_parts(
                        f"ch{idx + 1} {tag} bagwall",
                        "bag-wall",
                        fb_mat,
                        (x0, cy0 + g.port_width + 0.06, cz),
                        (x1, cy0 + b_y1, cz + g.bagwall_height),
                        "x",
                        brick_length=g.brick_length,
                        course_height=g.brick_thickness,
                    )
                )

    return parts


def _walls_doors_and_partitions(kiln: ChamberKiln, g: ChamberKilnGeometry) -> list[KilnPart]:
    """Coursed front, back, partitions, side gable walls, bricked doors, spy & stoke plugs."""
    parts: list[KilnPart] = []
    w_mat = kiln.chambers.material.text()
    d_mat = kiln.door.material.text()
    hw = g.outside_width / 2
    hi = g.width / 2
    envelopes = [_arch_envelope(g, idx) for idx in range(g.count)]

    # Front wall (y in [-wall .. 0]) with chamber 1 inlet flues when wood-fired
    front_cuts: list[bd.Part] = [envelopes[0]]
    if g.fb_mode == "transverse-sloped":
        for xc in _evenly_spaced_centers(g.width, g.inlet_count, g.inlet_width):
            front_cuts.append(
                box(
                    (xc - g.inlet_width / 2, -g.wall - 0.02, g.grate_z),
                    (xc + g.inlet_width / 2, 0.02, g.grate_z + g.inlet_height),
                )
            )
    elif g.fb_mode == "dogi-dome":
        for xc in _evenly_spaced_centers(g.fb_width, g.inlet_count, g.inlet_width):
            front_cuts.append(
                box(
                    (xc - g.inlet_width / 2, -g.wall - 0.02, g.grate_z),
                    (xc + g.inlet_width / 2, 0.02, g.grate_z + g.inlet_height),
                )
            )
    elif g.fb_mode == "sunken-channel":
        for xc in _evenly_spaced_centers(g.width, g.inlet_count, g.inlet_width):
            front_cuts.append(
                box(
                    (xc - g.inlet_width / 2, -g.wall - 0.02, g.pit_floor_z),
                    (xc + g.inlet_width / 2, 0.02, g.pit_floor_z + g.inlet_height),
                )
            )
    parts.extend(
        laid.coursed_wall_parts(
            "front wall",
            "wall",
            w_mat,
            (-hw, -g.wall, g.foundation_z),
            (hw, 0.0, g.height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=front_cuts,
        )
    )

    # Back wall behind last chamber with floor-level exit flues inside chimney bore
    last_y1 = g.chamber_y1(g.count - 1)
    last_z = g.chamber_z(g.count - 1)
    exit_cuts: list[bd.Part] = [envelopes[-1]]
    exit_span = min(
        g.width,
        g.chimney_base_width if g.chimney_shape in ("round", "pipe-on-stack") else g.chimney_width,
    )
    for xc in _evenly_spaced_centers(exit_span, g.exit_count, g.exit_width):
        exit_cuts.append(
            box(
                (xc - g.exit_width / 2, last_y1 - 0.02, last_z),
                (xc + g.exit_width / 2, last_y1 + g.wall + 0.02, last_z + g.exit_height),
            )
        )
    parts.extend(
        laid.coursed_wall_parts(
            "back wall",
            "wall",
            w_mat,
            (-hw, last_y1, g.foundation_z),
            (hw, last_y1 + g.wall, last_z + g.height),
            "x",
            brick_length=g.brick_length,
            course_height=g.brick_thickness,
            cutters=exit_cuts,
        )
    )

    # Inter-chamber partitions with floor-level transfer flues & stepped vault clearance
    for idx in range(g.count - 1):
        py0 = g.chamber_y1(idx)
        py1 = py0 + g.wall
        next_z = g.chamber_z(idx + 1)
        p_cuts: list[bd.Part] = [envelopes[idx], envelopes[idx + 1]]
        for xc in _evenly_spaced_centers(g.width, g.part_flue_count, g.part_flue_width):
            p_cuts.append(
                box(
                    (xc - g.part_flue_width / 2, py0 - 0.02, next_z),
                    (xc + g.part_flue_width / 2, py1 + 0.02, next_z + g.part_flue_height),
                )
            )
        parts.extend(
            laid.coursed_wall_parts(
                f"partition {idx + 1}-{idx + 2}",
                "wall",
                w_mat,
                (-hw, py0, g.foundation_z),
                (hw, py1, next_z + g.height),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=p_cuts,
            )
        )

    # Per-chamber side walls (gable ends clipped to vault intrados), doors, spy & side ports
    for idx in range(g.count):
        cy0, cy1 = g.chamber_y0(idx), g.chamber_y1(idx)
        cz = g.chamber_z(idx)
        vc = g.vault_curve(idx)
        ym = 0.5 * (cy0 + cy1)
        v_polys = vc.ring_polygons(cy0, g.arch_thickness, steps=20)
        v_in = [poly[0] for poly in v_polys] + [v_polys[-1][1]]
        pts_gable = [(cy0, g.foundation_z), *v_in, (cy1, g.foundation_z)]

        # Door polygon (shared across sides requested by door_side)
        dh = g.door_height
        dw2 = g.door_width / 2
        if g.door_shape == "arched":
            r_arch = min(dw2, 0.35 * dh)
            spr = cz + dh - r_arch
            d_pts = [(ym - dw2, cz), (ym - dw2, spr)]
            for k in range(1, 10):
                ang = math.pi - math.pi * k / 10
                d_pts.append((ym + r_arch * math.cos(ang), spr + r_arch * math.sin(ang)))
            d_pts.extend([(ym + dw2, spr), (ym + dw2, cz)])
        else:
            d_pts = [(ym - dw2, cz), (ym - dw2, cz + dh), (ym + dw2, cz + dh), (ym + dw2, cz)]

        for s_tag, sx0, sx1, is_host in (
            ("left", -hw, -hi, g.door_side in ("left", "both")),
            ("right", hi, hw, g.door_side in ("right", "both")),
        ):
            mask = along_profile(pts_gable, sx0 - 0.01, sx1 + 0.01)
            cuts: list[bd.Part] = []

            # Chamber 2+ wood stoke holes OR Blakebrough right-side channel stoke holes
            extra_door_cuts: list[bd.Part] = []
            if g.fb_mode in ("transverse-sloped", "dogi-dome") and idx > 0 and g.stoke_width > 0:
                pier = 0.5 * (g.depth - g.door_width)
                sy0 = cy0 + max(0.012, 0.5 * (pier - g.stoke_width))
                sz0 = cz + g.stoke_z
                sc = box(
                    (sx0 - 0.02, sy0, sz0), (sx1 + 0.02, sy0 + g.stoke_width, sz0 + g.stoke_height)
                )
                cuts.append(sc)
                extra_door_cuts.append(sc)
                parts.append(
                    KilnPart(
                        f"ch{idx + 1} {s_tag} stoke plug",
                        "plug",
                        d_mat,
                        box((sx0, sy0, sz0), (sx1, sy0 + g.stoke_width, sz0 + g.stoke_height)),
                    )
                )
            elif g.fb_mode == "sunken-channel" and s_tag == "right":
                sz0 = cz + g.stoke_z
                for sy_i, sy_pos in enumerate((cy0 + 0.5 * g.fb_depth, cy0 + g.fb_depth + 0.08)):
                    sc = box(
                        (sx0 - 0.02, sy_pos, sz0),
                        (sx1 + 0.02, sy_pos + g.stoke_width, sz0 + g.stoke_height),
                    )
                    cuts.append(sc)
                    extra_door_cuts.append(sc)
                    parts.append(
                        KilnPart(
                            f"ch1 {s_tag} stoke {sy_i + 1} plug",
                            "plug",
                            d_mat,
                            box(
                                (sx0, sy_pos, sz0),
                                (sx1, sy_pos + g.stoke_width, sz0 + g.stoke_height),
                            ),
                        )
                    )
            elif g.fb_mode == "gas-burners":
                py0 = cy0 + 0.04
                cuts.append(
                    box((sx0 - 0.02, py0, cz), (sx1 + 0.02, py0 + g.port_width, cz + g.port_height))
                )
                # Eclipse compound injector barrel seated cleanly on outer wall port face
                bx = sx0 - 0.18 if s_tag == "left" else sx1
                parts.append(
                    KilnPart(
                        f"ch{idx + 1} {s_tag} injector",
                        "burner",
                        "cast iron",
                        cylinder_at(
                            (bx, py0 + 0.5 * g.port_width, cz + 0.5 * g.port_height),
                            (1.0, 0.0, 0.0),
                            0.026,
                            0.18,
                        ),
                    )
                )

            if is_host:
                cuts.append(along_profile(d_pts, sx0 - 0.02, sx1 + 0.02))
                # High gable spy hole or door-centered spy hole
                spy_yc = ym - (0.14 * g.depth if g.spy_z is not None else 0.0)
                spy_zc = cz + (g.spy_z if g.spy_z is not None else 0.62 * g.door_height)
                spy_pts = [
                    (
                        spy_yc + 0.5 * g.spy_width * math.cos(2 * math.pi * k / 16),
                        spy_zc + 0.5 * g.spy_height * math.sin(2 * math.pi * k / 16),
                    )
                    for k in range(16)
                ]
                spy_in_wall = g.spy_z is not None
                if spy_in_wall:
                    cuts.append(along_profile(spy_pts, sx0 - 0.02, sx1 + 0.02))
                    parts.append(
                        KilnPart(
                            f"ch{idx + 1} {s_tag} spy plug",
                            "plug",
                            d_mat,
                            along_profile(spy_pts, sx0, sx1),
                        )
                    )
                    parts.extend(
                        laid.coursed_wall_parts(
                            f"ch{idx + 1} {s_tag} door",
                            "door",
                            d_mat,
                            (sx0, ym - dw2, cz),
                            (sx1, ym + dw2, cz + dh),
                            "y",
                            brick_length=g.brick_length,
                            course_height=g.brick_thickness,
                            mask=along_profile(d_pts, sx0 - 0.01, sx1 + 0.01),
                            cutters=extra_door_cuts,
                            stagger=1,
                        )
                    )
                else:
                    door_spy_cut = along_profile(spy_pts, sx0 - 0.02, sx1 + 0.02)
                    parts.extend(
                        laid.coursed_wall_parts(
                            f"ch{idx + 1} {s_tag} door",
                            "door",
                            d_mat,
                            (sx0, ym - dw2, cz),
                            (sx1, ym + dw2, cz + dh),
                            "y",
                            brick_length=g.brick_length,
                            course_height=g.brick_thickness,
                            mask=along_profile(d_pts, sx0 - 0.01, sx1 + 0.01),
                            cutters=(door_spy_cut, *extra_door_cuts),
                            stagger=1,
                        )
                    )
                    parts.append(
                        KilnPart(
                            f"ch{idx + 1} {s_tag} spy plug",
                            "plug",
                            d_mat,
                            along_profile(spy_pts, sx0, sx1),
                        )
                    )

            parts.extend(
                laid.coursed_wall_parts(
                    f"ch{idx + 1} {s_tag} wall",
                    "wall",
                    w_mat,
                    (sx0, cy0, g.foundation_z),
                    (sx1, cy1, cz + g.height + g.arch_rise),
                    "y",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                    mask=mask,
                    cutters=cuts,
                    stagger=1,
                )
            )
    return parts


def _vault_and_chimney_parts(kiln: ChamberKiln, g: ChamberKilnGeometry) -> list[KilnPart]:
    """Circular or pointed voussoir vaults, skewbacks, rear chimney, dampers & ware setting."""
    parts: list[KilnPart] = []
    a_mat = kiln.arch.material.text()
    ch_mat = kiln.chimney.material.text()
    dm_mat = kiln.chimney.damper_material.text()
    hw = g.outside_width / 2

    for idx in range(g.count):
        vc = g.vault_curve(idx)
        y0, y1 = g.chamber_y0(idx), g.chamber_y1(idx)
        clip_min = y0 - (g.wall if idx == 0 else 0.48 * g.wall)
        clip_max = y1 + (g.wall if idx == g.count - 1 else 0.48 * g.wall)
        clip_box = box(
            (-hw - 0.02, clip_min, vc.springing - 0.02),
            (hw + 0.02, clip_max, vc.springing + g.arch_rise + g.arch_thickness + 0.05),
        )
        polys = vc.ring_polygons(y0, g.arch_thickness, steps=20)
        for v_i, poly in enumerate(polys, start=1):
            vous = common(along_profile(poly, -hw, hw), clip_box)
            parts.append(KilnPart(f"ch{idx + 1} arch v{v_i}", "arch", a_mat, vous))
        if g.arch_overcoat_thickness > 0.0 and kiln.arch.overcoat_material is not None:
            ov_mat = kiln.arch.overcoat_material.text()
            ov_top = (
                vc.springing + g.arch_rise + g.arch_thickness + g.arch_overcoat_thickness + 0.05
            )
            ov_clip = box(
                (-hw - 0.02, clip_min, vc.springing - 0.02),
                (hw + 0.02, clip_max, ov_top),
            )
            ov_polys = vc.ring_polygons(
                y0, g.arch_overcoat_thickness, steps=20, offset=g.arch_thickness
            )
            for v_i, poly in enumerate(ov_polys, start=1):
                clipped = along_profile(poly, -hw, hw) & ov_clip
                if isinstance(clipped, bd.Part) and float(clipped.volume) > 1.0:
                    parts.append(
                        KilnPart(f"ch{idx + 1} vault overcoat {v_i}", "overcoat", ov_mat, clipped)
                    )

    # Rear chimney plinth + square / round / pipe-on-stack chimney shaft + slide damper
    last_z = g.chamber_z(g.count - 1)
    cw2 = g.chimney_width / 2
    cw_out = cw2 + g.chimney_wall
    cy0, cy1, cy_b = g.chimney_y0, g.chimney_y1, g.chimney_back_y
    if g.chimney_shape == "round":
        base_w = max(g.chimney_base_width, g.chimney_width + 2.0 * g.chimney_wall)
        bw2 = base_w / 2
        ym_c = cy0 + bw2
        if last_z > g.foundation_z + laid.HAIR:
            parts.extend(
                laid.coursed_wall_parts(
                    "chimney base",
                    "chimney-base",
                    ch_mat,
                    (-bw2, cy0, g.foundation_z),
                    (bw2, cy0 + base_w, last_z),
                    "x",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                    stagger=1,
                )
            )
        trans_h = min(g.height, max(g.exit_height + g.brick_thickness, 0.45))
        r_in = cw2
        r_out = r_in + g.chimney_wall
        cyl_bore = cylinder_at((0.0, ym_c, last_z - 0.02), (0.0, 0.0, 1.0), r_in, trans_h + 0.04)
        throat_cut = box(
            (-min(g.width, g.chimney_base_width) / 2, cy0 - 0.02, last_z - 0.01),
            (min(g.width, g.chimney_base_width) / 2, ym_c, last_z + g.exit_height),
        )
        parts.extend(
            laid.coursed_wall_parts(
                "chimney square foot",
                "chimney",
                ch_mat,
                (-bw2, cy0, last_z),
                (bw2, cy0 + base_w, last_z + trans_h),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=(cyl_bore, throat_cut),
                stagger=1,
            )
        )
        shaft_h = max(0.15, g.chimney_height - trans_h)
        n_rings = max(4, min(14, round(shaft_h / (3.0 * g.brick_thickness))))
        shift = bd.Location((0.0, ym_c * MM, 0.0))
        for ri in range(n_rings):
            za = last_z + trans_h + shaft_h * ri / n_rings
            zb = last_z + trans_h + shaft_h * (ri + 1) / n_rings
            ring_ps = laid.ring_course_parts(
                f"chimney ring {ri + 1}",
                "chimney",
                ch_mat,
                r_in,
                r_out,
                za,
                zb,
                12,
                angle_offset=15.0 if ri % 2 == 1 else 0.0,
            )
            parts.extend(
                KilnPart(p.name, p.kind, p.material, p.solid.moved(shift)) for p in ring_ps
            )
        damper_d = cylinder_at(
            (0.0, ym_c, last_z + trans_h + shaft_h),
            (0.0, 0.0, 1.0),
            r_out,
            g.damper_thickness,
        )
        damper_cut = box(
            (-r_out - 0.02, ym_c - r_out - 0.02, last_z + trans_h + shaft_h - 0.01),
            (
                0.25 * r_in,
                ym_c + r_out + 0.02,
                last_z + trans_h + shaft_h + g.damper_thickness + 0.02,
            ),
        )
        damper_part = damper_d & damper_cut
        assert isinstance(damper_part, bd.Part)
        parts.append(KilnPart("chimney damper", "damper", dm_mat, damper_part))
    elif g.chimney_shape == "pipe-on-stack":
        brick_h = g.chimney_height - g.chimney_pipe_height
        base_w = max(g.chimney_base_width, g.chimney_width + 2.0 * g.chimney_wall)
        bw2 = base_w / 2
        ym_c = cy0 + bw2
        if last_z > g.foundation_z + laid.HAIR:
            parts.extend(
                laid.coursed_wall_parts(
                    "chimney base",
                    "chimney-base",
                    ch_mat,
                    (-bw2, cy0, g.foundation_z),
                    (bw2, cy0 + base_w, last_z),
                    "x",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                    stagger=1,
                )
            )
        bore = box(
            (-cw2, cy0 + 0.5 * (base_w - g.chimney_depth), last_z - 0.02),
            (cw2, cy0 + 0.5 * (base_w + g.chimney_depth), last_z + brick_h + 0.02),
        )
        throat_cut = box(
            (-min(g.width, g.chimney_base_width) / 2, cy0 - 0.02, last_z - 0.01),
            (min(g.width, g.chimney_base_width) / 2, ym_c, last_z + g.exit_height),
        )
        parts.extend(
            laid.coursed_wall_parts(
                "chimney brick stack",
                "chimney",
                ch_mat,
                (-bw2, cy0, last_z),
                (bw2, cy0 + base_w, last_z + brick_h),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=(bore, throat_cut),
                stagger=1,
            )
        )
        r_pipe = g.chimney_pipe_diameter / 2
        r_pipe_out = r_pipe + g.chimney_pipe_wall
        pipe_z0 = last_z + brick_h
        cap_t = 0.025
        cap_plate = box((-bw2, cy0, pipe_z0), (bw2, cy0 + base_w, pipe_z0 + cap_t)) - cylinder_at(
            (0.0, ym_c, pipe_z0 - 0.01), (0.0, 0.0, 1.0), r_pipe, cap_t + 0.02
        )
        assert isinstance(cap_plate, bd.Part)
        parts.append(KilnPart("chimney pipe collar", "chimney", dm_mat, cap_plate))
        pipe_ring = laid.ring_course_parts(
            "chimney pipe",
            "chimney",
            kiln.chimney.damper_material.text(),
            r_pipe,
            r_pipe_out,
            pipe_z0 + cap_t,
            last_z + g.chimney_height,
            8,
        )
        shift = bd.Location((0.0, ym_c * MM, 0.0))
        parts.extend(KilnPart(p.name, p.kind, p.material, p.solid.moved(shift)) for p in pipe_ring)
        parts.append(
            KilnPart(
                "chimney damper",
                "damper",
                dm_mat,
                box(
                    (-r_pipe_out, ym_c - r_pipe_out, last_z + g.chimney_height),
                    (
                        -0.25 * r_pipe,
                        ym_c + r_pipe_out,
                        last_z + g.chimney_height + g.damper_thickness,
                    ),
                ),
            )
        )
    else:
        if last_z > g.foundation_z + laid.HAIR:
            parts.extend(
                laid.coursed_wall_parts(
                    "chimney base",
                    "chimney-base",
                    ch_mat,
                    (-cw_out, cy0, g.foundation_z),
                    (cw_out, cy_b, last_z),
                    "x",
                    brick_length=g.brick_length,
                    course_height=g.brick_thickness,
                    stagger=1,
                )
            )
        bore = box((-cw2, cy0, last_z - 0.02), (cw2, cy1, last_z + g.chimney_height + 0.02))
        parts.extend(
            laid.coursed_wall_parts(
                "chimney",
                "chimney",
                ch_mat,
                (-cw_out, cy0, last_z),
                (cw_out, cy_b, last_z + g.chimney_height),
                "x",
                brick_length=g.brick_length,
                course_height=g.brick_thickness,
                cutters=(bore,),
            )
        )
        parts.append(
            KilnPart(
                "chimney damper",
                "damper",
                dm_mat,
                box(
                    (-cw_out, cy0 - 0.01, last_z + g.chimney_height),
                    (
                        -cw2 + 0.35 * g.chimney_width,
                        cy_b + 0.01,
                        last_z + g.chimney_height + g.damper_thickness,
                    ),
                ),
            )
        )

    # Kiln setting posts & shelves inside each chamber
    clear_front = (
        g.trough_length
        if g.fb_mode == "transverse-sloped"
        else (
            0.06
            if g.fb_mode == "dogi-dome"
            else (
                g.fb_depth
                if g.fb_mode == "sunken-channel"
                else g.port_width + g.bagwall_thickness + 0.06
            )
        )
    )
    ps = g.post_size
    for idx in range(g.count):
        cy0 = g.chamber_y0(idx)
        cz = g.chamber_z(idx)
        avail = g.depth - (clear_front if idx == 0 or g.fb_mode == "gas-burners" else 0.06)
        sy0 = cy0 + g.depth - 0.5 * (avail + min(avail, g.shelf_depth))
        sd = min(avail - 0.04, g.shelf_depth)
        sx0 = -g.shelf_width / 2
        tier_h = max(0.08, (g.height - g.tiers * g.shelf_thickness - 0.06) / g.tiers)
        z = cz
        for tier in range(1, g.tiers + 1):
            for px, py, tag in (
                (sx0, sy0, "fl"),
                (sx0 + g.shelf_width - ps, sy0, "fr"),
                (sx0, sy0 + sd - ps, "bl"),
                (sx0 + g.shelf_width - ps, sy0 + sd - ps, "br"),
            ):
                parts.append(
                    KilnPart(
                        f"ch{idx + 1} post t{tier} {tag}",
                        "post",
                        ch_mat,
                        box((px, py, z), (px + ps, py + ps, z + tier_h)),
                    )
                )
            parts.append(
                KilnPart(
                    f"ch{idx + 1} shelf {tier}",
                    "shelf",
                    kiln.chambers.floor_material.text(),
                    box(
                        (sx0, sy0, z + tier_h),
                        (sx0 + g.shelf_width, sy0 + sd, z + tier_h + g.shelf_thickness),
                    ),
                )
            )
            z += tier_h + g.shelf_thickness
    return parts


def build(kiln: ChamberKiln) -> ChamberKilnSolid:
    """Build the brick-by-brick OpenCascade solid of a multi-chamber / climbing chamber kiln."""
    g = ChamberKilnGeometry.of(kiln)
    parts: list[KilnPart] = [
        *_firebox_and_floor_parts(kiln, g),
        *_walls_doors_and_partitions(kiln, g),
        *_vault_and_chimney_parts(kiln, g),
    ]
    return Solid(g, tuple(parts))
