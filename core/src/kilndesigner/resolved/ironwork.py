"""Structural sizing, thermal-expansion checks, and cut lists for kiln ironwork.

Uses the Heyman rigid-block arch and dome LP solvers (``kilndesigner.v2.statics.arch`` and
``dome``), AISC v16.0 section properties (``resolved.steel``), HarbisonWalker's 12,000 psi
hot-binding allowable stress (``docs/research/kiln-hardware.md §4.7.4``), EN 1993-1-2 Table 3.1
elevated-temperature steel reduction factors (``docs/research/bands-and-bottle-kilns.md §1``),
and spring-restraint mechanics (``docs/research/arch-springs.md``).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from kilndesigner.resolved.solid import KilnPart, box
from kilndesigner.resolved.steel import (
    IN,
    Angle,
    BarMember,
    Channel,
    FlatBar,
    SpringSpec,
    Steel,
    TieRodSpec,
)
from kilndesigner.resolved.steel import weight as steel_weight
from kilndesigner.v2.statics import arch as arch_statics
from kilndesigner.v2.statics import dome as dome_statics
from kilndesigner.v2.statics.rigid import Status
from kilndesigner.v2.statics.sources import MU_COLD, MU_HOT

PSI_TO_PA = 6894.757293168361
LB_TO_KG = 0.45359237
M_TO_FT = 1.0 / 0.3048
STEEL_E_PA = 29_000_000.0 * PSI_TO_PA  # 29e6 psi (arch-springs.md §5)
HWI_ALLOWABLE_PA = 12_000.0 * PSI_TO_PA  # HarbisonWalker furnace-binding limit (§4.7.4)
A36_FU_PA = 58_000.0 * PSI_TO_PA  # ASTM A36 minimum tensile strength
A36_FY_PA = 36_000.0 * PSI_TO_PA  # ASTM A36 minimum yield strength
DEFAULT_THERMAL_STRAIN = 0.006  # 0.6% reversible thermal expansion (arch-springs.md §2)

# EN 1993-1-2:2005 Table 3.1 effective-yield reduction factor (bands-and-bottle-kilns.md §1)
_EN1993_KY: tuple[tuple[float, float], ...] = (
    (20.0, 1.000),
    (100.0, 1.000),
    (200.0, 1.000),
    (300.0, 1.000),
    (400.0, 1.000),
    (500.0, 0.780),
    (600.0, 0.470),
    (700.0, 0.230),
    (800.0, 0.110),
    (900.0, 0.060),
    (1000.0, 0.040),
    (1100.0, 0.020),
    (1200.0, 0.000),
)


def steel_yield_factor(temp_c: float) -> float:
    """EN 1993-1-2 Table 3.1 effective-yield reduction factor k_y,theta at ``temp_c``."""
    if temp_c <= 400.0:
        return 1.0
    if temp_c >= 1200.0:
        return 0.0
    for (t0, k0), (t1, k1) in itertools.pairwise(_EN1993_KY):
        if t0 <= temp_c <= t1:
            frac = (temp_c - t0) / (t1 - t0)
            return k0 + frac * (k1 - k0)
    return 0.0  # pragma: no cover


def allowable_binding_stress_pa(temp_c: float = 150.0, fos_ultimate: float = 5.0) -> float:
    """Allowable tensile/bending stress (Pa) for hot kiln steel bindings.

    Uses the lesser of HarbisonWalker's 12,000 psi furnace-binding limit and Norton's FoS=5
    derated by EN 1993-1-2 ``k_y`` when steel exceeds 400 °C.
    """
    ky = steel_yield_factor(temp_c)
    if ky <= 0.0:
        return 0.0
    base = min(HWI_ALLOWABLE_PA, A36_FU_PA / fos_ultimate)
    return base * ky


@dataclass(frozen=True)
class ArchThrustInput:
    """Inputs for sizing buckstays and tie rods supporting a circular sprung arch."""

    span_m: float
    rise_m: float
    thickness_m: float
    density_kg_m3: float
    arch_length_m: float
    spring_height_m: float
    buckstay_span_m: float
    buckstay_section: Angle | Channel
    buckstay_count_per_side: int
    tie_rod: TieRodSpec | None = None
    tie_rod_count: int = 2
    spring: SpringSpec | None = None
    springs_per_rod: int = 2
    thermal_strain: float = DEFAULT_THERMAL_STRAIN
    steel_temp_c: float = 150.0
    overburden_thickness_m: float = 0.0
    overburden_density_kg_m3: float = 0.0


@dataclass(frozen=True)
class FrameCheckResult:
    """Structural check result for buckstays, tie rods, and optional expansion springs."""

    cold_thrust_n_per_m: float
    hot_thrust_n_per_m: float
    design_thrust_n_per_m: float
    tributary_force_n: float
    buckstay_moment_nm: float
    buckstay_stress_pa: float
    buckstay_allowable_pa: float
    buckstay_utilization: float
    tie_rod_force_n: float
    tie_rod_stress_pa: float | None
    tie_rod_allowable_pa: float
    tie_rod_utilization: float | None
    span_growth_m: float
    spring_travel_ok: bool | None
    spring_temp_ok: bool | None
    status: str  # "pass" | "overstressed" | "unbraced"
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "cold_thrust_n_per_m": self.cold_thrust_n_per_m,
            "hot_thrust_n_per_m": self.hot_thrust_n_per_m,
            "design_thrust_n_per_m": self.design_thrust_n_per_m,
            "tributary_force_n": self.tributary_force_n,
            "buckstay_moment_nm": self.buckstay_moment_nm,
            "buckstay_stress_pa": self.buckstay_stress_pa,
            "buckstay_allowable_pa": self.buckstay_allowable_pa,
            "buckstay_utilization": self.buckstay_utilization,
            "tie_rod_force_n": self.tie_rod_force_n,
            "tie_rod_stress_pa": self.tie_rod_stress_pa,
            "tie_rod_allowable_pa": self.tie_rod_allowable_pa,
            "tie_rod_utilization": self.tie_rod_utilization,
            "span_growth_m": self.span_growth_m,
            "spring_travel_ok": self.spring_travel_ok,
            "spring_temp_ok": self.spring_temp_ok,
            "status": self.status,
            "notes": list(self.notes),
        }

    def markdown(self) -> str:
        lines = [
            f"- **Arch thrust (cold -> design):** "
            f"{self.cold_thrust_n_per_m / 4.44822 * M_TO_FT:.0f}"
            f" -> {self.design_thrust_n_per_m / 4.44822 * M_TO_FT:.0f} lbf/ft"
            f" ({self.design_thrust_n_per_m:.0f} N/m)",
            f"- **Buckstay bending stress:** {self.buckstay_stress_pa / PSI_TO_PA:,.0f} psi"
            f" / {self.buckstay_allowable_pa / PSI_TO_PA:,.0f} psi"
            f" ({self.buckstay_utilization:.0%} utilization) — **{self.status}**",
        ]
        if self.tie_rod_stress_pa is not None and self.tie_rod_utilization is not None:
            lines.append(
                f"- **Tie-rod tensile stress:** {self.tie_rod_stress_pa / PSI_TO_PA:,.0f} psi"
                f" ({self.tie_rod_utilization:.0%} utilization)"
            )
        for note in self.notes:
            lines.append(f"  - {note}")
        return "\n".join(lines)


def _arch_thrust_bounds(inp: ArchThrustInput) -> tuple[float, float]:
    overburden = (
        (arch_statics.Overburden(inp.overburden_thickness_m, inp.overburden_density_kg_m3),)
        if inp.overburden_thickness_m > 1e-6 and inp.overburden_density_kg_m3 > 0.0
        else ()
    )
    ring = arch_statics.ArchRing.from_span_rise(
        inp.span_m,
        inp.rise_m,
        inp.thickness_m,
        inp.density_kg_m3,
        depth=1.0,
        voussoirs=28,
        overburden=overburden,
    )
    cold = arch_statics.thrust(ring, MU_COLD.value, sense=1)
    h_cold = cold.value if cold.status is Status.OPTIMAL else 0.0
    if ring.straight_line_fits:
        # When a straight line fits inside the ring, rigid-block upper bound is unbounded;
        # cap at HarbisonWalker 4.5x cold-thrust practice multiple for studio framing.
        return h_cold, max(h_cold * 4.5, h_cold)
    hot = arch_statics.thrust(ring, MU_HOT.value, sense=-1)
    h_hot = hot.value if hot.status is Status.OPTIMAL and math.isfinite(hot.value) else h_cold * 4.5
    return h_cold, max(h_hot, h_cold)


def check_buckstay_frame(inp: ArchThrustInput) -> FrameCheckResult:
    """Evaluate arch horizontal thrust against buckstay bending, tie-rod tension, and springs."""
    if inp.buckstay_count_per_side < 1 or inp.buckstay_span_m <= 0:
        raise ValueError("buckstay_count_per_side and buckstay_span_m must be positive")
    h_cold, h_max = _arch_thrust_bounds(inp)
    delta_s = inp.thermal_strain * inp.span_m
    notes: list[str] = []

    spring_travel_ok: bool | None = None
    spring_temp_ok: bool | None = None
    if inp.spring is not None and inp.tie_rod is not None and inp.tie_rod_count > 0:
        k_rod = inp.tie_rod.tensile_area * STEEL_E_PA / max(inp.span_m, 0.25)
        k_spring_total = inp.spring.rate_n_per_m / max(1, inp.springs_per_rod)
        k_eq = 1.0 / (1.0 / k_spring_total + 1.0 / k_rod)
        n_rods = max(1, inp.tie_rod_count)
        h_preload_total = inp.spring.preload_n * n_rods
        h_spring_n = h_preload_total + n_rods * k_eq * delta_s
        h_design = min(max(h_spring_n / max(inp.arch_length_m, 0.1), h_cold), h_max)
        per_spring_deflection = delta_s / max(1, inp.springs_per_rod)
        avail_travel = inp.spring.free_length - inp.spring.solid_height
        preload_travel = inp.spring.preload_n / inp.spring.rate_n_per_m
        spring_travel_ok = (preload_travel + per_spring_deflection) < avail_travel * 0.90
        spring_temp_ok = inp.steel_temp_c <= inp.spring.max_temp_c
        if not spring_travel_ok:
            notes.append("Spring travel near solid height under arch thermal growth.")
        if not spring_temp_ok:
            notes.append(
                f"Steel temp {inp.steel_temp_c:.0f} °C exceeds spring limit "
                f"{inp.spring.max_temp_c:.0f} °C; mount springs outside insulation."
            )
    else:
        h_design = h_max

    trib_length = inp.arch_length_m / inp.buckstay_count_per_side
    p_trib = h_design * trib_length
    a = min(max(inp.spring_height_m, 0.05 * inp.buckstay_span_m), 0.95 * inp.buckstay_span_m)
    b = inp.buckstay_span_m - a
    m_max = p_trib * a * b / inp.buckstay_span_m
    sx = inp.buckstay_section.sx
    if sx <= 0:
        raise ValueError(f"section {inp.buckstay_section.name!r} has non-positive section modulus")
    sigma_b = m_max / sx
    allowable = allowable_binding_stress_pa(inp.steel_temp_c)
    util_b = sigma_b / allowable if allowable > 0 else math.inf

    t_top = p_trib * a / inp.buckstay_span_m
    total_top_force = h_design * inp.arch_length_m * (a / inp.buckstay_span_m)
    if inp.tie_rod is not None and inp.tie_rod_count > 0:
        rod_force = total_top_force / inp.tie_rod_count
        sigma_t = rod_force / inp.tie_rod.tensile_area
        util_t = sigma_t / allowable if allowable > 0 else math.inf
    else:
        rod_force = t_top
        sigma_t = None
        util_t = None
        notes.append("No overhead tie rods specified; top rail/angle carries arch reaction alone.")

    overstressed = util_b > 1.0 or (util_t is not None and util_t > 1.0)
    status = "overstressed" if overstressed else "pass"
    if util_b > 1.0:
        notes.append(
            f"Buckstay {inp.buckstay_section.name} exceeds {allowable / PSI_TO_PA:,.0f} psi "
            f"hot-binding allowable ({util_b:.0%}); upsize angle or add channel buckstays."
        )
    if util_t is not None and util_t > 1.0:
        notes.append(
            f"Tie-rod stress exceeds {allowable / PSI_TO_PA:,.0f} psi "
            f"({util_t:.0%}); upsize UNC rod."
        )

    return FrameCheckResult(
        cold_thrust_n_per_m=h_cold,
        hot_thrust_n_per_m=h_max,
        design_thrust_n_per_m=h_design,
        tributary_force_n=p_trib,
        buckstay_moment_nm=m_max,
        buckstay_stress_pa=sigma_b,
        buckstay_allowable_pa=allowable,
        buckstay_utilization=util_b,
        tie_rod_force_n=rod_force,
        tie_rod_stress_pa=sigma_t,
        tie_rod_allowable_pa=allowable,
        tie_rod_utilization=util_t,
        span_growth_m=delta_s,
        spring_travel_ok=spring_travel_ok,
        spring_temp_ok=spring_temp_ok,
        status=status,
        notes=tuple(notes),
    )


@dataclass(frozen=True)
class HoopBandCheckResult:
    """Dome-base hoop tension check per EN 1993-1-2 and Norton/HarbisonWalker limits."""

    dome_thrust_n_per_rad: float
    total_radial_thrust_n: float
    band_tension_n: float
    band_stress_pa: float
    allowable_pa: float
    utilization: float
    status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "dome_thrust_n_per_rad": self.dome_thrust_n_per_rad,
            "total_radial_thrust_n": self.total_radial_thrust_n,
            "band_tension_n": self.band_tension_n,
            "band_stress_pa": self.band_stress_pa,
            "allowable_pa": self.allowable_pa,
            "utilization": self.utilization,
            "status": self.status,
        }


def check_hoop_band(
    diameter_m: float,
    rise_m: float,
    thickness_m: float,
    density_kg_m3: float,
    band_bar: FlatBar,
    band_count: int = 1,
    band_temp_c: float = 200.0,
) -> HoopBandCheckResult:
    """Evaluate dome horizontal thrust carried by circular flat-bar hoop bands."""
    if band_count < 1:
        raise ValueError("band_count must be at least 1")
    shell = dome_statics.DomeShell.from_span_rise(
        diameter_m, rise_m, thickness_m, density_kg_m3, rings=40
    )
    h_rad = dome_statics.springing_thrust(shell, MU_HOT.value, sense=-1, hoops=False)
    if not math.isfinite(h_rad):
        h_rad = dome_statics.springing_thrust(shell, MU_COLD.value, sense=1, hoops=True)
    # Hoop ring tension T = H_per_radian (since H_per_radian = q_r * R_spring = T)
    total_radial = 2.0 * math.pi * h_rad
    tension_per_band = h_rad / band_count
    stress = tension_per_band / band_bar.area
    allowable = allowable_binding_stress_pa(band_temp_c)
    util = stress / allowable if allowable > 0 else math.inf
    return HoopBandCheckResult(
        dome_thrust_n_per_rad=h_rad,
        total_radial_thrust_n=total_radial,
        band_tension_n=tension_per_band,
        band_stress_pa=stress,
        allowable_pa=allowable,
        utilization=util,
        status="pass" if util <= 1.0 else "overstressed",
    )


@dataclass(frozen=True)
class CutListRow:
    """One grouped entry in a steel fabrication cut list."""

    role: str
    section: str
    count: int
    cut_length_m: float
    total_length_m: float
    total_weight_kg: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "section": self.section,
            "count": self.count,
            "cut_length_m": self.cut_length_m,
            "cut_length_in": self.cut_length_m / IN,
            "total_length_m": self.total_length_m,
            "total_length_ft": self.total_length_m * M_TO_FT,
            "total_weight_kg": self.total_weight_kg,
            "total_weight_lb": self.total_weight_kg / LB_TO_KG,
        }


def steel_cut_list(members: Sequence[Steel]) -> tuple[CutListRow, ...]:
    """Group steel members by ``(role, section.name, length_mm)`` for shop cutting."""
    grouped: dict[tuple[str, str, int], list[Steel]] = {}
    for m in members:
        key = (m.role, m.section.name, round(m.length * 1000.0))
        grouped.setdefault(key, []).append(m)
    rows: list[CutListRow] = []
    for (role, sec, _mm), items in grouped.items():
        cut_len = items[0].length
        rows.append(
            CutListRow(
                role=role,
                section=sec,
                count=len(items),
                cut_length_m=cut_len,
                total_length_m=sum(i.length for i in items),
                total_weight_kg=steel_weight(tuple(items)),
            )
        )
    rows.sort(key=lambda r: (r.role, r.section, -r.cut_length_m))
    return tuple(rows)


def cut_list_markdown(members: Sequence[Steel]) -> str:
    """Format a shop steel cut list table in Markdown."""
    rows = steel_cut_list(members)
    if not rows:
        return "No steel members modeled."
    total_kg = sum(r.total_weight_kg for r in rows)
    total_m = sum(r.total_length_m for r in rows)
    lines = [
        "| Role | Section | Qty | Cut length | Total length | Weight |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| {r.role} | `{r.section}` | {r.count} | "
            f'{r.cut_length_m / IN:.2f}" ({r.cut_length_m * 1000:.0f} mm) | '
            f"{r.total_length_m * M_TO_FT:.1f} ft ({r.total_length_m:.2f} m) | "
            f"{r.total_weight_kg / LB_TO_KG:.1f} lb ({r.total_weight_kg:.1f} kg) |"
        )
    lines.append(
        f"| **Total** | | **{sum(r.count for r in rows)}** | | "
        f"**{total_m * M_TO_FT:.1f} ft ({total_m:.2f} m)** | "
        f"**{total_kg / LB_TO_KG:.1f} lb ({total_kg:.1f} kg)** |"
    )
    return "\n".join(lines)


def damper_guide_rails(
    name_prefix: str,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z_base: float,
    bar: FlatBar,
    material: str = "A36 steel",
) -> list[KilnPart]:
    """Two parallel steel guide rails flanking a sliding damper along the y-axis."""
    t = bar.thickness
    w = bar.width
    left = BarMember(
        f"{name_prefix} left guide", "damper guide", bar, (x0 - t, y0, z_base), "y", y1 - y0, "x"
    )
    right = BarMember(
        f"{name_prefix} right guide", "damper guide", bar, (x1, y0, z_base), "y", y1 - y0, "x"
    )
    stop = box((x0 - t, y1, z_base), (x1 + t, y1 + t, z_base + w))
    return [
        KilnPart(left.name, "steel", material, left.solid),
        KilnPart(right.name, "steel", material, right.solid),
        KilnPart(f"{name_prefix} stop", "steel", material, stop),
    ]
