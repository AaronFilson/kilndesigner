"""Full-range home & studio castable mix physics, dry-out/burnout sheets, and checks.

Models castables from pure bagged fireclay + water (~1690–2050 kg/m³ across dried, dehydrated,
and sintered states) and dense grog/calcium-aluminate mixes (~2000–2450 kg/m³) down to
burnout, foamed, crushed-IFB, rice-hull-ash, perlite, and vermiculite mixes (~280–1250 kg/m³).

Effective thermal conductivity uses the 3D randomly-oriented isotropic spheroid Bruggeman (1935)
Differential Effective Medium (DEM) integral (Norris, Sheng & Callegari 1985; Zimmerman 1989) over
a multi-mineral solid skeleton k_s(T) (Munro 1997; Kingery et al. 1954; Hildmann & Schneider 2005;
Horai 1971; Birch & Clark 1940; VDI Heat Atlas) and Kiradjiev et al. (2019) radiative-conductive
pore fluid k_p(T) with Osborn (1985) temperature-dependent emissivity. Every calculated quantity
carries ``Step`` working provenance and evaluable ``ADR 0013`` ``Sheet`` checks.

Sources: ``docs/research/studio-castables.md`` and ``docs/research/castables.md``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Literal

from kilndesigner.ingredients import WATER_DENSITY, Ingredient, MineralPhase, ingredients
from kilndesigner.sheet import Check, Sheet
from kilndesigner.thermal.air import T_MAX as AIR_T_MAX
from kilndesigner.thermal.air import T_MIN as AIR_T_MIN
from kilndesigner.thermal.air import air
from kilndesigner.thermal.conductivity import Conductivity
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer, TransientWall
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import Q_, Quantity, parse_quantity, si
from kilndesigner.v2.spec import Band, CastableMixSpec
from kilndesigner.working import Step, show

SIGMA_SB = 5.670374419e-8  # W/(m²·K⁴), Stefan–Boltzmann constant
US_QUART_M3 = 0.000946352946  # 1 US liquid quart in m³ (shop-floor foam check cup)
MAX_SINGLE_LAYER_DRYOUT_M = 0.2286  # 9 in HWI UR-14 single-layer dry-out rule envelope
ASTM_C401_DENSE_MIN_KG_M3 = 1682.0  # 105 lb/ft³ oven-dried bulk density cutoff (ASTM C401)

# Carbohydrate / cellulose mean HHV (17.38 MJ/kg: starch 17.41, cellulose 17.36; Martínez-Navarro
# et al. 2019 [S51]) & exact glucan (C6H10O5)n stoichiometric air (5.117 kg/kg, 162.14 g/mol).
ORGANIC_HHV_J_PER_KG = 17.38e6
ORGANIC_STOICH_AIR_KG_PER_KG = 5.117

# Oven-dry wood (50% C, 6% H, 44% O, Pettersen 1984; v2/heat/sources.py WOOD_NET_DRY [W2]/[W3]).
WOOD_HHV_J_PER_KG = 19.0e6
WOOD_STOICH_AIR_KG_PER_KG = 5.91

# First-firing endotherms (castables-minerals.md §6 [M16], [S15], [M17]):
# - Free water 20 -> 100 °C sensible (335.1) + evaporation (2256.4) = 2591.5 kJ/kg
# - Kaolinite dehydroxylation: 573–616 kJ/kg (midpoint 594.5); theoretical kaolinite LOI 13.96%
_WATER_EVAP_MJ_PER_KG = 2.5915
_KAOLINITE_DEHYDROX_MJ_PER_KG = 0.5945
_KAOLINITE_LOI_FRAC = 0.13956

# Thresholds (studio-castables.md §1–§3; masonry-materials.md §4b.1; castables-minerals.md §1.1).
CLAY_SINTER_K = 1273.15  # ~1000 °C ceramic sintering threshold
KYANITE_ACTIVATION_K = 1473.15  # ~1200 °C kyanite mullitization onset
ORGANIC_BURNOUT_END_K = 773.15  # ~500 °C organic burnout completion
QUARTZ_INVERSION_K = 846.15  # 573 °C α↔β quartz inversion
CRISTOBALITE_ONSET_K = 1073.15  # ~800 °C RHA cristobalite crystallization onset [S118]
NA2O_SIO2_EUTECTIC_K = 1063.15  # 790 °C Na2O–SiO2 eutectic (HWI Fig 3)
CAS_IMPURE_FLUX_K = 1423.15  # ~1150 °C quaternary CaO-Al2O3-SiO2-Fe2O3 liquid onset
CAS_MULLITE_EUTECTIC_K = 1618.15  # 1345 °C mullite-anorthite-silica eutectic (Osborn & Muan 1960)
REDUCTION_FE_ONSET_K = 673.15  # ~400 °C Boudouard CO disintegration window (ASTM C288)
_BURNOUT_SPAN_K = 310.0  # 240–550 °C starch/cellulose oxidation span [S54]

_PHASE_CRYSTAL_DENSITY_KG_M3: dict[MineralPhase, float] = {
    "fireclay": 2650.0,
    "mullite": 3050.0,
    "corundum": 3987.0,
    "quartz": 2650.0,
    "amorphous_silica": 2200.0,
    "cement_bond": 3050.0,
}

# Standard temperature grids (kelvin) for Conductivity and VDI HeatCapacity curves.
_K_TEMPS_K: tuple[float, ...] = tuple(
    273.15 + c for c in (20, 100, 200, 400, 600, 800, 1000, 1200, 1400)
)
_CP_TEMPS_K: tuple[float, ...] = (293.15, 673.15, 873.15, 1073.15, 1273.15, 1473.15)

# VDI Heat Atlas (2nd ed., 2010) mean c_pm (J/(kg·K)) at (20, 400, 600, 800, 1000, 1200) °C;
# 20 °C anchor from ASHRAE / fired aluminosilicate datum (800 J/(kg·K), masonry-materials.md §3),
# 400..1200 °C directly from VDI table (studio-castables.md §5.2 [S100]).
_VDI_MINERAL_CP: dict[MineralPhase, tuple[float, ...]] = {
    "fireclay": (800.0, 956.0, 997.0, 1021.0, 1037.0, 1054.0),
    "cement_bond": (800.0, 956.0, 997.0, 1021.0, 1037.0, 1054.0),
    "mullite": (800.0, 987.0, 1035.0, 1065.0, 1087.0, 1109.0),
    "corundum": (780.0, 1011.0, 1066.0, 1099.0, 1124.0, 1150.0),
    "quartz": (740.0, 915.0, 944.0, 961.0, 969.0, 979.0),
    "amorphous_silica": (740.0, 917.0, 946.0, 963.0, 972.0, 982.0),
}

# Pore morphology regimes for 3D randomly-oriented isotropic spheroid DEM depolarization L:
# (L_nominal, L_lo_k (more oblate microcracks), L_hi_k (more spherical closed pores)).
MorphologyRegime = Literal["closed_foam", "sintered_ceramic", "granular_castable"]
_MORPHOLOGY_DEPOL: dict[MorphologyRegime, tuple[float, float, float]] = {
    "closed_foam": (0.50, 0.68, 1.0 / 3.0),
    "sintered_ceramic": (0.78, 0.86, 0.62),
    "granular_castable": (0.87, 0.93, 0.76),
}

_PCT_NUM_RE = re.compile(r"\d+(?:\.\d+)?")

FiringState = Literal["sintered", "unsintered", "dried"]


class CastableError(ValueError):
    """Raised when a studio castable recipe is incomplete, inconsistent, or out of range."""


@dataclass(frozen=True)
class MixPart:
    """One dry/solid batched ingredient in SI units."""

    ingredient: str
    mass_kg: float
    density_kg_m3: float | None = None
    price_usd_per_kg: float | None = None


@dataclass(frozen=True)
class MeasuredMix:
    """Measured fired test-bar values overriding unmeasured shrinkage/density estimates."""

    fired_density_kg_m3: float | None = None
    linear_shrinkage_pct: float | None = None
    fired_to_k: float | None = None


@dataclass(frozen=True)
class CastableRecipe:
    """A home, vernacular, or studio castable batch recipe in SI units."""

    id: str
    name: str
    parts: tuple[MixPart, ...]
    water_kg: float
    foam_pct: float = 0.0
    measured: MeasuredMix | None = None
    firing_state: FiringState = "sintered"
    note: str | None = None
    source: str | None = None

    @classmethod
    def from_quantities(
        cls,
        *,
        id: str,
        name: str,
        parts: Sequence[
            tuple[str, str | Quantity] | tuple[str, str | Quantity, str | Quantity | None]
        ],
        water: str | Quantity,
        foam_pct: float = 0.0,
        measured_fired_density: str | Quantity | None = None,
        measured_shrinkage_pct: float | None = None,
        measured_fired_to: str | Quantity | None = None,
        firing_state: FiringState = "sintered",
        note: str | None = None,
        source: str | None = None,
    ) -> CastableRecipe:
        """Build a ``CastableRecipe`` from Pint quantity strings (e.g. ``'50 lb'``)."""
        parsed_parts: list[MixPart] = []
        for entry in parts:
            ing_id = entry[0]
            mass_q = parse_quantity(entry[1], "[mass]") if isinstance(entry[1], str) else entry[1]
            dens_val: float | None = None
            if len(entry) == 3 and entry[2] is not None:
                dq = (
                    parse_quantity(entry[2], "[mass] / [length] ** 3")
                    if isinstance(entry[2], str)
                    else entry[2]
                )
                dens_val = float(si(dq, "kg/m**3"))
            parsed_parts.append(
                MixPart(
                    ingredient=ing_id,
                    mass_kg=float(si(mass_q, "kg")),
                    density_kg_m3=dens_val,
                )
            )
        wq = parse_quantity(water, "[mass]") if isinstance(water, str) else water
        measured: MeasuredMix | None = None
        if (
            measured_fired_density is not None
            or measured_shrinkage_pct is not None
            or measured_fired_to is not None
        ):
            fd = None
            if measured_fired_density is not None:
                fdq = (
                    parse_quantity(measured_fired_density, "[mass] / [length] ** 3")
                    if isinstance(measured_fired_density, str)
                    else measured_fired_density
                )
                fd = float(si(fdq, "kg/m**3"))
            ft = None
            if measured_fired_to is not None:
                ftq = (
                    parse_quantity(measured_fired_to, "[temperature]")
                    if isinstance(measured_fired_to, str)
                    else measured_fired_to
                )
                ft = float(si(ftq, "K"))
            measured = MeasuredMix(
                fired_density_kg_m3=fd,
                linear_shrinkage_pct=measured_shrinkage_pct,
                fired_to_k=ft,
            )
        return cls(
            id=id,
            name=name,
            parts=tuple(parsed_parts),
            water_kg=float(si(wq, "kg")),
            foam_pct=foam_pct,
            measured=measured,
            firing_state=firing_state,
            note=note,
            source=source,
        )

    @classmethod
    def bagged_fireclay_and_water(
        cls,
        clay_id: str = "greenstripe",
        *,
        bag_mass: str | Quantity = "50 lb",
        water_fraction_of_dry: float = 0.25,
        firing_state: FiringState = "sintered",
    ) -> CastableRecipe:
        """Baseline studio mix: one bag of raw fireclay/kaolin mixed with water."""
        if water_fraction_of_dry <= 0.0 or water_fraction_of_dry > 1.0:
            raise CastableError(
                f"water_fraction_of_dry must lie in (0, 1], got {water_fraction_of_dry}"
            )
        cat = ingredients()
        if clay_id not in cat:
            raise CastableError(f"unknown clay ingredient {clay_id!r}")
        clay = cat[clay_id]
        mq = parse_quantity(bag_mass, "[mass]") if isinstance(bag_mass, str) else bag_mass
        m_kg = float(si(mq, "kg"))
        w_pct = water_fraction_of_dry * 100.0
        return cls(
            id=f"bag-{clay_id}-water-{firing_state}",
            name=f"Bagged {clay.name} + {w_pct:.0f} wt% water ({firing_state})",
            parts=(MixPart(ingredient=clay_id, mass_kg=m_kg),),
            water_kg=m_kg * water_fraction_of_dry,
            foam_pct=0.0,
            firing_state=firing_state,
            source="studio-castables.md §2.2",
        )

    @classmethod
    def from_spec(
        cls,
        mix_spec: CastableMixSpec,
        *,
        firing_state: FiringState = "sintered",
    ) -> CastableRecipe:
        """Convert a resolved ``CastableMixSpec`` from ``KilnSpec`` into a ``CastableRecipe``."""
        if not mix_spec.ingredients:
            raise CastableError(f"castable mix {mix_spec.id!r} has no ingredients")
        if mix_spec.water is None or not math.isfinite(mix_spec.water.point):
            raise CastableError(f"castable mix {mix_spec.id!r} water mass is not given")
        parts: list[MixPart] = []
        for idx, item in enumerate(mix_spec.ingredients):
            if not item.ingredient:
                raise CastableError(
                    f"castable mix {mix_spec.id!r} ingredient[{idx}] name is not given"
                )
            if item.mass is None or not math.isfinite(item.mass.point):
                raise CastableError(
                    f"castable mix {mix_spec.id!r} ingredient {item.ingredient!r} mass is not given"
                )
            dens = (
                item.density.point
                if item.density is not None and math.isfinite(item.density.point)
                else None
            )
            price = (
                item.price.point
                if item.price is not None and math.isfinite(item.price.point)
                else None
            )
            parts.append(
                MixPart(
                    ingredient=item.ingredient,
                    mass_kg=item.mass.point,
                    density_kg_m3=dens,
                    price_usd_per_kg=price,
                )
            )
        foam_pct = 0.0
        if mix_spec.foam is not None:
            if not math.isfinite(mix_spec.foam.point):
                raise CastableError(f"castable mix {mix_spec.id!r} foam share is unbounded")
            foam_pct = mix_spec.foam.point * 100.0
        measured: MeasuredMix | None = None
        if mix_spec.measured is not None:
            m = mix_spec.measured
            fd = (
                m.fired_density.point
                if m.fired_density is not None and math.isfinite(m.fired_density.point)
                else None
            )
            sh = (
                m.shrinkage.point * 100.0
                if m.shrinkage is not None and math.isfinite(m.shrinkage.point)
                else None
            )
            ft = (
                m.fired_to.point
                if m.fired_to is not None and math.isfinite(m.fired_to.point)
                else None
            )
            if fd is not None or sh is not None or ft is not None:
                measured = MeasuredMix(
                    fired_density_kg_m3=fd,
                    linear_shrinkage_pct=sh,
                    fired_to_k=ft,
                )
        return cls(
            id=mix_spec.id,
            name=mix_spec.name or mix_spec.id,
            parts=tuple(parts),
            water_kg=mix_spec.water.point,
            foam_pct=foam_pct,
            measured=measured,
            firing_state=firing_state,
        )


@dataclass(frozen=True)
class DryoutSchedule:
    """First-firing dry-out and organic-burnout schedule for a monolithic castable layer."""

    thickness_m: float
    ramp_k_per_hour: float
    steam_hold_temp_k: float
    steam_hold_hours: float
    dehydration_hold_temp_k: float
    dehydration_hold_hours: float
    high_temp_hold_temp_k: float
    high_temp_hold_hours: float
    burnout_hold_temp_k: float | None
    burnout_hold_hours: float
    total_hours_to_600c: float
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class CastableFinding:
    """One grounded engineering check finding for a studio castable mix or layer."""

    code: str
    severity: Literal["error", "warning", "info"]
    title: str
    detail: str
    metric: str | None = None
    reference: str | None = None
    check: Check | None = None


@dataclass(frozen=True)
class CastableModel:
    """Complete mass, volume, shrinkage, porosity, thermal, and dry-out model of a studio mix."""

    recipe: CastableRecipe
    morphology: MorphologyRegime
    dry_mass_kg: float
    water_mass_kg: float
    water_pct_dry: float
    wet_mass_kg: float
    solid_volume_m3: float
    cast_volume_m3: float
    wet_density_kg_m3: float
    wet_quart_weight_kg: float
    fired_mass_kg: float
    estimated_drying_shrinkage_pct: float
    estimated_total_shrinkage_pct: float
    applied_linear_shrinkage_pct: float
    shrinkage_is_measured: bool
    dried_density_kg_m3: float
    fired_density_zero_shrink_kg_m3: float
    fired_density_est_shrink_kg_m3: float
    fired_density_kg_m3: float
    density_band_kg_m3: Band
    dry_mass_per_cast_m3_kg: float
    water_liters_per_cast_m3: float
    intergranular_porosity: float
    total_skeletal_porosity: float
    characteristic_pore_mm: float
    role_mass_shares: dict[str, float]
    mineral_volume_shares: dict[MineralPhase, float]
    conductivity: Conductivity
    conductivity_lo: Conductivity
    conductivity_hi: Conductivity
    specific_heat: HeatCapacity
    max_service_temperature_k: float | None
    limiting_ingredient_id: str | None
    limiting_note: str | None
    free_water_kg_per_m3: float
    structural_loi_water_kg_per_m3: float
    first_firing_water_evap_mj_per_m3: float
    first_firing_dehydroxylation_mj_per_m3: float
    organic_burnout_kg_per_m3: float
    organic_heat_mj_per_m3: float
    stoichiometric_air_kg_per_m3: float
    clay_free_quartz_share: float
    cement_fe2o3_max: float
    calcined_cao_to_al2o3: float
    biogenic_silica_share: float
    sodium_silicate_share: float
    batch_cost_usd: float | None
    cost_per_cast_m3_usd: float | None
    steps: tuple[Step, ...]

    @property
    def material_kind(self) -> Literal["insulating_castable", "dense_castable"]:
        """ASTM C401 castable class from oven-dried bulk density (<=1682 kg/m³ -> insulating)."""
        eff_dried = self.dried_density_kg_m3
        if (
            self.shrinkage_is_measured
            and self.recipe.measured is not None
            and self.recipe.measured.fired_density_kg_m3 is not None
        ):
            active_vol = self.fired_mass_kg / self.fired_density_kg_m3
            retained_hyd_kg = min(
                self.water_mass_kg,
                0.20 * self.dry_mass_kg * self.role_mass_shares.get("cement", 0.0),
            )
            eff_dried = (self.dry_mass_kg + retained_hyd_kg) / active_vol
        return "insulating_castable" if eff_dried <= ASTM_C401_DENSE_MIN_KG_M3 else "dense_castable"

    def to_layer(
        self,
        thickness_m: float,
        *,
        bound: Literal["nominal", "lo", "hi"] = "nominal",
        name: str | None = None,
    ) -> Layer:
        """Return a transient/steady ``thermal.transient.Layer`` for this modeled castable."""
        if thickness_m <= 0.0:
            raise CastableError(f"layer thickness must be > 0 m, got {thickness_m}")
        k_curve = (
            self.conductivity
            if bound == "nominal"
            else (self.conductivity_lo if bound == "lo" else self.conductivity_hi)
        )
        tag = "dense" if self.material_kind == "dense_castable" else "insulating"
        return Layer(
            name=name or f"mix:{self.recipe.id}:{tag}",
            thickness=thickness_m,
            conductivity=k_curve,
            density=self.fired_density_kg_m3,
            heat_capacity=self.specific_heat,
        )

    def dryout_schedule(
        self,
        thickness_m: float,
        *,
        backed_or_sealed: bool = False,
    ) -> DryoutSchedule:
        """Compute HWI UR-14 / IC-1 first-firing dry-out schedule (refuses >9-in/sealed pours)."""
        if thickness_m <= 0.0:
            raise CastableError(f"layer thickness must be > 0 m, got {thickness_m}")
        if backed_or_sealed:
            raise CastableError(
                "single-layer HWI dry-out schedule refuses vapor-trapped or multi-layer pours "
                "without cold-face vent holes (ADR 0009; castables-minerals.md §3)"
            )
        if thickness_m > MAX_SINGLE_LAYER_DRYOUT_M + 1e-6:
            mm = thickness_m * 1000.0
            raise CastableError(
                f"layer thickness {mm:.0f} mm exceeds 229 mm (9 in) HWI single-layer "
                "dry-out schedule envelope (ADR 0009; castables.md §8.2)"
            )
        inches = thickness_m / 0.0254
        clay_share = self.role_mass_shares.get("clay", 0.0)
        has_secar = any(p.ingredient == "secar-71" for p in self.recipe.parts if p.mass_kg > 0)
        # HWI UR-14 / Kerneos: 30 °F/h (16.67 K/h) for dense high-purity CAC or dense clay;
        # 50 °F/h (27.78 K/h) for standard insulating / medium-purity castables.
        dense_low_perm = (has_secar and self.total_skeletal_porosity < 0.45) or (
            clay_share >= 0.40 and self.total_skeletal_porosity < 0.40
        )
        ramp_k_h = (30.0 * 5.0 / 9.0) if dense_low_perm else (50.0 * 5.0 / 9.0)
        hold_h = max(1.0, inches)
        org_share = self.role_mass_shares.get("organic", 0.0)
        burnout_temp_k: float | None = 673.15 if org_share >= 0.02 else None
        burnout_h = max(2.0, 0.75 * inches) if burnout_temp_k is not None else 0.0
        climb_h = (873.15 - 293.15) / ramp_k_h
        total_h = climb_h + 3.0 * hold_h + burnout_h
        steps = (
            Step(
                name="Dry-out ramp rate",
                value=f"{ramp_k_h:.1f} K/h ({ramp_k_h * 1.8:.0f} °F/h)",
                formula=(
                    "16.7 K/h (30 °F/h) if dense high-purity CAC or dense clay "
                    "else 27.8 K/h (50 °F/h)"
                ),
                inputs={
                    "porosity": f"{self.total_skeletal_porosity:.2f}",
                    "clay_share": f"{clay_share:.2f}",
                },
                reference="HWI Handbook (2005) UR-14 (hwi-handbook.md §3.3; castables.md §8.2)",
            ),
            Step(
                name="HWI UR-14 gas-temperature holds",
                value=(
                    f"{hold_h:.2f} h at 121 °C (250 °F) + {hold_h:.2f} h at 260 °C (500 °F) "
                    f"+ {hold_h:.2f} h at 538 °C (1000 °F)"
                ),
                formula="max(1 h, thickness / 25.4 mm)",
                inputs={"thickness": show(Q_(thickness_m, "m"), "in")},
                reference="HWI Handbook (2005) UR-14 (hwi-handbook.md §3.3; castables.md §8.2)",
            ),
        )
        return DryoutSchedule(
            thickness_m=thickness_m,
            ramp_k_per_hour=ramp_k_h,
            steam_hold_temp_k=394.26,  # 121.1 °C (250 °F)
            steam_hold_hours=hold_h,
            dehydration_hold_temp_k=533.15,  # 260.0 °C (500 °F)
            dehydration_hold_hours=hold_h,
            high_temp_hold_temp_k=810.93,  # 537.8 °C (1000 °F)
            high_temp_hold_hours=hold_h,
            burnout_hold_temp_k=burnout_temp_k,
            burnout_hold_hours=burnout_h,
            total_hours_to_600c=total_h,
            steps=steps,
        )


def air_conductivity_w_mk(temp_k: float) -> float:
    """Air thermal conductivity (W/(m·K)) from Holman table, extended >1000 K by (T/1000)^0.75."""
    clamped = max(AIR_T_MIN, min(AIR_T_MAX, temp_k))
    base = air(clamped).conductivity
    if temp_k <= AIR_T_MAX:
        return base
    return base * (temp_k / AIR_T_MAX) ** 0.75


def pore_wall_emissivity(temp_k: float) -> float:
    """Temperature-dependent hemispherical pore-wall emissivity (Osborn 1985; Jones et al. 2019).

    Mirrors ``v2/heat/sources.py`` ``EMISSIVITY_LINES["dense-medium"]`` × ``HEMISPHERICAL`` (0.95).
    """
    tc_clamped = max(673.0, min(1673.0, temp_k))
    return 0.95 * (0.84 - 2.0e-4 * tc_clamped)


def mineral_solid_conductivity_w_mk(phase: MineralPhase, temp_k: float) -> float:
    """Zero-porosity solid mineral conductivity k_s(T) in W/(m·K) (studio-castables.md §5.2)."""
    tk = max(293.15, min(1773.15, temp_k))
    tc = tk - 273.15
    if phase == "fireclay":
        # Dense fired kaolinite/metakaolin matrix calibrated from VDI Fireclay / High-duty [S100].
        return 1.65 + 0.00040 * tc
    if phase == "mullite":
        # 5.28 W/(m·K) at 100 °C (Hildmann & Schneider 2005 [S43]); Kingery et al. 1954 [S114].
        return 2.35 + 1095.0 / tk
    if phase == "corundum":
        # Munro (1997) NIST SRD 30 [S116]: 33.0 (20 °C), 11.4 (500 °C), 7.22 (1000 °C).
        return 1.35 + 6880.0 / (tk - 76.0)
    if phase == "quartz":
        # Horai (1971) 7.69 W/(m·K) at 25 °C; Birch & Clark (1940) 1/T to 3.0 plateau [S115].
        return max(3.0, 2293.0 / tk)
    if phase == "amorphous_silica":
        # Goodfellow [S4] / Crystran [S5] 1.38 W/(m·K) at 20 °C + VDI Fused silica [S100].
        return 1.37 + 0.00050 * tc
    # cement_bond: dense anorthite / calcium aluminate (Horai 1971; Birch & Clark 1940 [S115]).
    return 1.50 + 0.00015 * tc


def bruggeman_dem_k(
    k_solid: float,
    k_pore: float,
    porosity: float,
    depol_l: float,
    *,
    dim: Literal[2, 3] = 3,
) -> float:
    """Differential Effective Medium (DEM) for ellipsoidal pores.

    For ``dim=3`` (default), solves the exact closed-form integral for **3D randomly-oriented
    isotropic spheroids** with principal depolarization factors ``(L, (1-L)/2, (1-L)/2)``
    (Bruggeman 1935; Norris, Sheng & Callegari 1985; Zimmerman 1989 [S111]). At ``L = 1/3``
    this reduces to the classical spherical Bruggeman formula; as ``L -> 1`` it approaches the
    3D Hashin–Shtrikman lower bound (ME-2).

    For ``dim=2``, solves the 2D aligned cylindrical-pore ODE ``((k-kp)/(ks-kp))*(ks/k)^L = 1-phi``
    (used for 2D circular-pore RVE verification with ``L = 0.50``).
    """
    if not (0.0 <= depol_l < 1.0):
        raise CastableError(f"depolarization factor L must lie in [0, 1), got {depol_l}")
    if porosity <= 0.0:
        return k_solid
    if porosity >= 0.995:
        return k_pore
    if math.isclose(k_solid, k_pore, rel_tol=1e-9, abs_tol=1e-12):
        return k_solid
    target = 1.0 - porosity
    lo, hi = min(k_pore, k_solid), max(k_pore, k_solid)
    if dim == 2:
        for _ in range(56):
            mid = 0.5 * (lo + hi)
            lhs = ((mid - k_pore) / (k_solid - k_pore)) * (k_solid / mid) ** depol_l
            if lhs < target:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)
    a1 = (3.0 * depol_l * (1.0 - depol_l)) / (1.0 + 3.0 * depol_l)
    a2 = (2.0 * (3.0 * depol_l - 1.0) ** 2) / ((5.0 - 3.0 * depol_l) * (1.0 + 3.0 * depol_l))
    c_s = 5.0 - 3.0 * depol_l
    c_p = 1.0 + 3.0 * depol_l
    num3 = c_s * k_solid + c_p * k_pore
    for _ in range(56):
        mid = 0.5 * (lo + hi)
        lhs = (
            ((mid - k_pore) / (k_solid - k_pore))
            * (k_solid / mid) ** a1
            * (num3 / (c_s * mid + c_p * k_pore)) ** a2
        )
        if lhs < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _select_morphology(
    recipe: CastableRecipe,
    role_shares: Mapping[str, float],
) -> MorphologyRegime:
    cement_share = role_shares.get("cement", 0.0)
    if recipe.firing_state == "dried":
        return "closed_foam" if cement_share >= 0.08 else "sintered_ceramic"
    if recipe.firing_state == "unsintered":
        return "granular_castable"
    lightweight_share = role_shares.get("lightweight", 0.0)
    if recipe.foam_pct >= 25.0 and cement_share < 0.12:
        return "closed_foam"
    if cement_share >= 0.08 or lightweight_share >= 0.15:
        return "granular_castable"
    return "sintered_ceramic"


def _parse_quartz_midpoint(text: str | None) -> float:
    """Parse free-quartz percentage string (e.g. '10–20 %') into a midpoint mass fraction."""
    if not text:
        return 0.0
    nums = [float(m) for m in _PCT_NUM_RE.findall(text)]
    if not nums:
        return 0.0
    return (sum(nums) / len(nums)) / 100.0


def _estimate_shrinkage_pct(
    *,
    parts: Sequence[tuple[MixPart, Ingredient, float]],
    dry_mass_kg: float,
    solid_vol_m3: float,
    kyanite_share: float,
    cement_share: float,
) -> tuple[float, float, bool]:
    """Estimate (drying_shrinkage_pct, total_cone10_shrinkage_pct, used_choice) when unmeasured.

    Uses multiplicative SHAB compounding ``1 - (1 - d)(1 - f)`` (Digitalfire SHAB protocol).
    Where a clay has no sourced SHAB figures (e.g. Greenstripe, EPK), falls back to a labelled
    ``choice:`` datum (6.0% drying from Lincoln Fireclay [S29], 5.5% firing). Kyanite expansion is
    held at 0.0% until grain size and firing hold are measured (castables.md §2.3 [S19]).
    """
    clay_vol = 0.0
    inert_vol = 0.0
    dry_sum = 0.0
    tot_sum = 0.0
    used_choice = False
    for _part, ing, p_vol in parts:
        if ing.role == "clay":
            clay_vol += p_vol
            if ing.drying_shrinkage_pct is not None and ing.firing_shrinkage_pct is not None:
                d_sh = ing.drying_shrinkage_pct
                f_sh = ing.firing_shrinkage_pct
            else:
                d_sh = ing.drying_shrinkage_pct if ing.drying_shrinkage_pct is not None else 6.0
                f_sh = ing.firing_shrinkage_pct if ing.firing_shrinkage_pct is not None else 5.5
                used_choice = True
            t_sh = (1.0 - (1.0 - d_sh / 100.0) * (1.0 - f_sh / 100.0)) * 100.0
            dry_sum += p_vol * d_sh
            tot_sum += p_vol * t_sh
        elif ing.role in ("aggregate", "quartz", "kyanite", "lightweight"):
            inert_vol += p_vol

    non_organic_vol = (
        clay_vol + inert_vol + sum(p_vol for _, ing, p_vol in parts if ing.role == "cement")
    )
    if clay_vol <= 0.0 or non_organic_vol <= 0.0:
        # Hydraulic cement castables have near-zero drying shrinkage (~0.1%) and ~0.4% reheat
        return 0.1, 0.5, True

    mean_clay_dry = dry_sum / clay_vol
    mean_clay_tot = tot_sum / clay_vol
    inert_frac = inert_vol / non_organic_vol
    skeleton_factor = max(0.0, 1.0 - inert_frac / 0.65)
    if inert_frac > 0.0 or cement_share > 0.0:
        used_choice = True
    green_cement_lock = max(0.10, 1.0 - cement_share / 0.10) if cement_share > 0.0 else 1.0
    est_dry = mean_clay_dry * skeleton_factor * green_cement_lock
    mean_clay_fire = max(0.0, mean_clay_tot - mean_clay_dry)
    est_fire = mean_clay_fire * max(0.15, skeleton_factor)
    total = (1.0 - (1.0 - est_dry / 100.0) * (1.0 - est_fire / 100.0)) * 100.0
    return max(0.0, est_dry), max(0.0, total), used_choice


def _characteristic_pore_mm(
    *,
    recipe: CastableRecipe,
    role_shares: Mapping[str, float],
) -> float:
    """Characteristic radiative pore size d_p (mm) from pore-forming mechanism."""
    coarse_light = sum(
        p.mass_kg
        for p in recipe.parts
        if p.ingredient
        in ("perlite", "vermiculite", "bubble-alumina", "rice-hulls", "straw", "newsprint")
    )
    dry_mass = sum(p.mass_kg for p in recipe.parts)
    coarse_share = coarse_light / dry_mass if dry_mass > 0 else 0.0
    fine_burnout = role_shares.get("organic", 0.0) + role_shares.get("lightweight", 0.0)
    if recipe.foam_pct >= 20.0 or coarse_share >= 0.10:
        return 0.28
    if fine_burnout >= 0.05 or recipe.foam_pct > 0.0:
        return 0.16
    return 0.08


def model_castable_mix(recipe: CastableRecipe) -> CastableModel:
    """Compute full mass/volume/porosity/thermal/dry-out physics and working for ``recipe``."""
    if not recipe.parts:
        raise CastableError(f"castable mix {recipe.id!r} has no ingredients")
    if recipe.water_kg < 0.0 or not math.isfinite(recipe.water_kg):
        raise CastableError(f"castable mix {recipe.id!r} water mass must be >= 0 kg")
    if not (0.0 <= recipe.foam_pct < 95.0):
        raise CastableError(
            f"castable mix {recipe.id!r} foam_pct must lie in [0, 95) %, got {recipe.foam_pct}"
        )

    catalog = ingredients()
    dry_mass = 0.0
    solid_vol = 0.0
    fired_sintered_mass = 0.0
    fired_grain_vol = 0.0
    fired_crystal_vol = 0.0
    organic_mass = 0.0
    organic_heat_j = 0.0
    stoich_air_kg = 0.0
    clay_loi_mass = 0.0
    clay_free_quartz_kg = 0.0
    biogenic_silica_kg = 0.0
    sodium_silicate_kg = 0.0
    tot_cao_kg = 0.0
    tot_al2o3_kg = 0.0

    role_masses: dict[str, float] = {}
    mineral_crystal_vols: dict[MineralPhase, float] = {}
    mineral_fired_masses: dict[MineralPhase, float] = {}
    resolved_parts: list[tuple[MixPart, Ingredient, float]] = []

    limit_k: float | None = None
    limit_ing_id: str | None = None
    limit_note: str | None = None

    all_priced = True
    batch_cost = 0.0

    for part in recipe.parts:
        if part.ingredient not in catalog:
            raise CastableError(
                f"castable mix {recipe.id!r} references unknown ingredient {part.ingredient!r}"
            )
        if part.mass_kg < 0.0 or not math.isfinite(part.mass_kg):
            raise CastableError(
                f"castable mix {recipe.id!r} ingredient {part.ingredient!r} mass must be >= 0"
            )
        if part.mass_kg == 0.0:
            continue
        ing = catalog[part.ingredient]
        if part.density_kg_m3 is not None:
            if part.density_kg_m3 <= 0.0:
                raise CastableError(
                    f"castable mix {recipe.id!r} ingredient {ing.id!r} density must be > 0"
                )
            rho_p = part.density_kg_m3
        elif ing.density is not None:
            rho_p = float(si(parse_quantity(ing.density), "kg/m**3"))
        else:
            raise CastableError(
                f"castable mix {recipe.id!r} ingredient {ing.id!r} has no particle density; "
                "provide density in the mix"
            )

        rho_fired_grain = (
            float(si(parse_quantity(ing.fired_density), "kg/m**3"))
            if ing.fired_density is not None
            else rho_p
        )
        rho_crystal = (
            float(si(parse_quantity(ing.crystal_density), "kg/m**3"))
            if ing.crystal_density is not None
            else max(rho_p, rho_fired_grain)
        )

        p_vol = part.mass_kg / rho_p
        dry_mass += part.mass_kg
        solid_vol += p_vol
        role_masses[ing.role] = role_masses.get(ing.role, 0.0) + part.mass_kg
        resolved_parts.append((part, ing, p_vol))

        rem_mass = part.mass_kg * (1.0 - ing.loi)
        fired_sintered_mass += rem_mass
        if ing.role == "organic":
            burned_kg = part.mass_kg * ing.loi
            organic_mass += burned_kg
            if part.ingredient == "wood-flour":
                organic_heat_j += burned_kg * WOOD_HHV_J_PER_KG
                stoich_air_kg += burned_kg * WOOD_STOICH_AIR_KG_PER_KG
            else:
                organic_heat_j += burned_kg * ORGANIC_HHV_J_PER_KG
                stoich_air_kg += burned_kg * ORGANIC_STOICH_AIR_KG_PER_KG
        elif ing.loi > 0.0:
            clay_loi_mass += part.mass_kg * ing.loi

        if ing.role != "quartz" and ing.quartz is not None:
            clay_free_quartz_kg += part.mass_kg * _parse_quartz_midpoint(ing.quartz)
        if ing.biogenic_silica:
            biogenic_silica_kg += part.mass_kg
        if ing.id == "sodium-silicate":
            sodium_silicate_kg += part.mass_kg
        if ing.cao is not None:
            tot_cao_kg += rem_mass * ing.cao
        if ing.al2o3 is not None:
            tot_al2o3_kg += rem_mass * ing.al2o3

        if rem_mass > 0.0:
            g_vol = rem_mass / rho_fired_grain
            c_vol = rem_mass / rho_crystal
            fired_grain_vol += g_vol
            fired_crystal_vol += c_vol
            shares: Mapping[MineralPhase, float] = (
                ing.mineral_shares
                if ing.mineral_shares is not None
                else {ing.mineral_phase or "fireclay": 1.0}
            )
            raw_v = {ph: w / _PHASE_CRYSTAL_DENSITY_KG_M3[ph] for ph, w in shares.items()}
            raw_v_sum = sum(raw_v.values())
            for ph, w in shares.items():
                mineral_fired_masses[ph] = mineral_fired_masses.get(ph, 0.0) + rem_mass * w
                mineral_crystal_vols[ph] = mineral_crystal_vols.get(ph, 0.0) + c_vol * (
                    raw_v[ph] / raw_v_sum
                )

        if part.price_usd_per_kg is not None:
            batch_cost += part.mass_kg * part.price_usd_per_kg
        else:
            all_priced = False

    if dry_mass <= 0.0:
        raise CastableError(f"castable mix {recipe.id!r} total dry mass must be > 0 kg")

    for part, ing, _ in resolved_parts:
        if part.mass_kg / dry_mass >= ing.limit_min_share and ing.limit is not None:
            ing_lim_k = float(si(parse_quantity(ing.limit), "K"))
            if limit_k is None or ing_lim_k < limit_k:
                limit_k = ing_lim_k
                limit_ing_id = ing.id
                limit_note = ing.limit_note

    cement_fe2o3_max = max(
        (
            ing.fe2o3 or 0.0
            for part, ing, _ in resolved_parts
            if ing.role == "cement" and part.mass_kg / dry_mass >= 0.02
        ),
        default=0.0,
    )
    if tot_al2o3_kg > 0.0:
        calcined_cao_to_al2o3 = tot_cao_kg / tot_al2o3_kg
    elif tot_cao_kg > 0.0:
        calcined_cao_to_al2o3 = math.inf
    else:
        calcined_cao_to_al2o3 = 0.0

    role_shares = {role: m / dry_mass for role, m in role_masses.items()}
    foam_share = recipe.foam_pct / 100.0
    water_vol = recipe.water_kg / WATER_DENSITY
    cast_vol = (solid_vol + water_vol) / (1.0 - foam_share)
    wet_mass = dry_mass + recipe.water_kg
    wet_density = wet_mass / cast_vol
    wet_quart_kg = wet_density * US_QUART_M3

    est_dry_sh, est_tot_sh, used_shrinkage_choice = _estimate_shrinkage_pct(
        parts=resolved_parts,
        dry_mass_kg=dry_mass,
        solid_vol_m3=solid_vol,
        kyanite_share=role_shares.get("kyanite", 0.0),
        cement_share=role_shares.get("cement", 0.0),
    )

    dry_vol_est = cast_vol * (1.0 - est_dry_sh / 100.0) ** 3
    # Retain ~20% chemically bound water on CAC mass in dried state, 0% on pure clay at 110 C
    retained_hyd_kg = min(recipe.water_kg, 0.20 * role_masses.get("cement", 0.0))
    dried_mass = dry_mass + retained_hyd_kg
    dried_density = dried_mass / dry_vol_est

    rho_zero_shrink = fired_sintered_mass / cast_vol
    fired_vol_est = cast_vol * (1.0 - est_tot_sh / 100.0) ** 3
    rho_est_shrink = fired_sintered_mass / fired_vol_est

    # State-dependent mass, volume, and density
    shrinkage_measured = False
    if recipe.firing_state == "dried":
        active_mass = dried_mass
        applied_sh = est_dry_sh
        active_vol = dry_vol_est
        active_grain_vol = solid_vol
        active_crystal_vol = 0.0
        for p, ing, _ in resolved_parts:
            rho_p_d = (
                p.density_kg_m3
                if p.density_kg_m3 is not None
                else float(si(parse_quantity(ing.density or "2.65 g/cm**3"), "kg/m**3"))
            )
            rho_c_d = (
                float(si(parse_quantity(ing.crystal_density), "kg/m**3"))
                if ing.crystal_density is not None
                else rho_p_d
            )
            # Use max(rho_p, rho_c) so unfired kyanite keeps 3610 kg/m³ (not fired 3030 kg/m³),
            # while microporous grains like perlite keep solid glass 2350 kg/m³ (not 320 kg/m³).
            active_crystal_vol += p.mass_kg / max(rho_p_d, rho_c_d)
        active_density = dried_density
        density_band = Band(
            lo=min(dry_mass / cast_vol, dried_density),
            hi=max(dry_mass / cast_vol, dried_density),
            nominal=dried_density,
        )
    elif recipe.firing_state == "unsintered":
        active_mass = fired_sintered_mass
        applied_sh = est_dry_sh
        active_vol = dry_vol_est
        active_grain_vol = fired_grain_vol
        active_crystal_vol = fired_crystal_vol
        active_density = active_mass / active_vol
        density_band = Band(
            lo=min(rho_zero_shrink, active_density),
            hi=max(rho_zero_shrink, active_density),
            nominal=active_density,
        )
    else:
        active_mass = fired_sintered_mass
        active_grain_vol = fired_grain_vol
        active_crystal_vol = fired_crystal_vol
        m = recipe.measured
        if m is not None and m.fired_density_kg_m3 is not None:
            if m.fired_density_kg_m3 <= 0.0:
                raise CastableError(
                    f"castable mix {recipe.id!r} measured fired density must be > 0"
                )
            shrinkage_measured = True
            active_density = m.fired_density_kg_m3
            active_vol = active_mass / active_density
            vol_ratio = active_vol / cast_vol
            applied_sh = (1.0 - vol_ratio ** (1.0 / 3.0)) * 100.0
            density_band = Band(active_density, active_density, active_density)
        elif m is not None and m.linear_shrinkage_pct is not None:
            if m.linear_shrinkage_pct >= 90.0:
                raise CastableError(
                    f"castable mix {recipe.id!r} linear shrinkage {m.linear_shrinkage_pct}% >= 90%"
                )
            shrinkage_measured = True
            applied_sh = m.linear_shrinkage_pct
            active_vol = cast_vol * (1.0 - applied_sh / 100.0) ** 3
            active_density = active_mass / active_vol
            density_band = Band(active_density, active_density, active_density)
        else:
            # For raw clay / zero-cement plastic bodies (est_tot_sh > 3%), drying + firing shrinkage
            # dominates fired density (e.g. bagged fireclay + water ~2028 kg/m³); for dimensional
            # castables (cement or high-grog), cast volume is primary with [zero, est] band.
            if role_shares.get("cement", 0.0) < 0.03 and est_tot_sh > 3.0:
                applied_sh = est_tot_sh
                active_vol = fired_vol_est
                active_density = rho_est_shrink
            else:
                applied_sh = 0.0
                active_vol = cast_vol
                active_density = rho_zero_shrink
            density_band = Band(
                lo=min(rho_zero_shrink, rho_est_shrink),
                hi=max(rho_zero_shrink, rho_est_shrink),
                nominal=active_density,
            )

    intergranular_phi = max(0.0, min(0.98, 1.0 - active_grain_vol / active_vol))
    # Cap skeletal porosity in [0.02, 0.96] even if a measured override approaches crystal density
    skeletal_phi = max(0.02, min(0.96, 1.0 - active_crystal_vol / active_vol))

    tot_min_vol = sum(mineral_crystal_vols.values())
    if tot_min_vol > 0.0:
        min_vol_shares: dict[MineralPhase, float] = {
            ph: v / tot_min_vol for ph, v in mineral_crystal_vols.items()
        }
    else:
        min_vol_shares = {"fireclay": 1.0}

    tot_min_mass = sum(mineral_fired_masses.values())
    if tot_min_mass > 0.0:
        min_mass_shares: dict[MineralPhase, float] = {
            ph: v / tot_min_mass for ph, v in mineral_fired_masses.items()
        }
    else:
        min_mass_shares = {"fireclay": 1.0}

    morphology = _select_morphology(recipe, role_shares)
    l_nom, l_lo_k, l_hi_k = _MORPHOLOGY_DEPOL[morphology]
    d_pore_mm = _characteristic_pore_mm(recipe=recipe, role_shares=role_shares)
    d_pore_m = d_pore_mm * 1e-3

    k_nom_vals: list[float] = []
    k_lo_vals: list[float] = []
    k_hi_vals: list[float] = []
    for tk in _K_TEMPS_K:
        ks = math.exp(
            sum(
                v * math.log(mineral_solid_conductivity_w_mk(ph, tk))
                for ph, v in min_vol_shares.items()
                if v > 0.0
            )
        )
        kp = (
            air_conductivity_w_mk(tk) + 2.0 * pore_wall_emissivity(tk) * SIGMA_SB * d_pore_m * tk**3
        )
        kn = bruggeman_dem_k(ks, kp, skeletal_phi, l_nom)
        kl = bruggeman_dem_k(ks, 0.85 * kp, skeletal_phi, l_lo_k)
        kh = bruggeman_dem_k(ks, 1.15 * kp, skeletal_phi, l_hi_k)
        k_nom_vals.append(kn)
        k_lo_vals.append(min(kl, kn))
        k_hi_vals.append(max(kh, kn))

    cp_vals = tuple(
        sum(min_mass_shares.get(ph, 0.0) * _VDI_MINERAL_CP[ph][idx] for ph in min_mass_shares)
        for idx in range(len(_CP_TEMPS_K))
    )

    free_w_m3 = recipe.water_kg / cast_vol
    loi_w_m3 = clay_loi_mass / cast_vol
    water_evap_mj_m3 = free_w_m3 * _WATER_EVAP_MJ_PER_KG
    dehydrox_mj_m3 = (loi_w_m3 / _KAOLINITE_LOI_FRAC) * _KAOLINITE_DEHYDROX_MJ_PER_KG
    org_m3 = organic_mass / cast_vol
    org_mj_m3 = (organic_heat_j / cast_vol) / 1e6
    stoich_air_m3 = stoich_air_kg / cast_vol

    cost_batch = batch_cost if all_priced else None
    cost_m3 = (batch_cost / cast_vol) if all_priced else None

    w_pct_dry = recipe.water_kg / dry_mass * 100.0
    qt_str = show(Q_(wet_quart_kg, "kg"), "lb")
    shrink_ref = (
        "choice: unmeasured SHAB/inert-skeleton attenuation (cast & fire ASTM C862/C865 test bars)"
        if (used_shrinkage_choice and not shrinkage_measured)
        else "studio-castables.md §2.2, §5.2; Digitalfire SHAB"
    )
    steps = (
        Step(
            name="Dry batch & mixing water",
            value=f"{dry_mass:.2f} kg dry + {recipe.water_kg:.2f} kg water ({w_pct_dry:.1f} wt%)",
            formula="m_dry = Σ m_i,  w_pct = 100 · m_water / m_dry",
            inputs={
                "ingredients": str(len(resolved_parts)),
                "foam_pct": f"{recipe.foam_pct:.1f} %",
            },
            reference="studio-castables.md §2.2",
        ),
        Step(
            name="Wet cast volume & US-quart check weight",
            value=f"{cast_vol * 1000:.2f} L ({wet_density:.0f} kg/m³; {qt_str} / US qt)",
            formula="V_cast = (Σ m_i/ρ_i + m_water/ρ_w) / (1 - f_foam)",
            inputs={
                "V_solid": f"{solid_vol * 1000:.2f} L",
                "V_water": f"{water_vol * 1000:.2f} L",
                "f_foam": f"{foam_share:.3f}",
            },
            reference="castables.md §1; studio-castables.md §2.2",
        ),
        Step(
            name=f"Modeled {recipe.firing_state} density & skeletal porosity",
            value=(
                f"{active_density:.0f} kg/m³ "
                f"(band {density_band.lo:.0f}..{density_band.hi:.0f} kg/m³), "
                f"φ_total = {skeletal_phi * 100:.1f} %"
            ),
            formula="ρ = m_state / (V_cast · (1 - ε_lin)³),  φ_total = 1 - V_crystal / V_state",
            inputs={
                "m_state": f"{active_mass:.2f} kg",
                "applied_shrinkage": f"{applied_sh:.1f} %",
                "est_total_shrinkage": f"{est_tot_sh:.1f} %",
            },
            reference=shrink_ref,
        ),
        Step(
            name="Effective thermal conductivity k(T) (3D isotropic DEM + Kiradjiev radiation)",
            value=(
                f"k(400 °C) = {k_nom_vals[3]:.3f}, k(800 °C) = {k_nom_vals[5]:.3f}, "
                f"k(1100 °C) = {0.5 * (k_nom_vals[6] + k_nom_vals[7]):.3f} W/(m·K)"
            ),
            formula="3D Norris–Zimmerman isotropic spheroid DEM; k_p = k_air + 2·ε(T)·σ·d_p·T³",
            inputs={
                "morphology": morphology,
                "L": f"{l_nom:.2f}",
                "d_pore": f"{d_pore_mm:.2f} mm",
            },
            reference=(
                "Norris, Sheng & Callegari 1985; Zimmerman 1989 [S111]; "
                "Kiradjiev et al. 2019 [S46]; Osborn 1985 [R5]"
            ),
        ),
    )

    return CastableModel(
        recipe=recipe,
        morphology=morphology,
        dry_mass_kg=dry_mass,
        water_mass_kg=recipe.water_kg,
        water_pct_dry=(recipe.water_kg / dry_mass) * 100.0,
        wet_mass_kg=wet_mass,
        solid_volume_m3=solid_vol,
        cast_volume_m3=cast_vol,
        wet_density_kg_m3=wet_density,
        wet_quart_weight_kg=wet_quart_kg,
        fired_mass_kg=fired_sintered_mass,
        estimated_drying_shrinkage_pct=est_dry_sh,
        estimated_total_shrinkage_pct=est_tot_sh,
        applied_linear_shrinkage_pct=applied_sh,
        shrinkage_is_measured=shrinkage_measured,
        dried_density_kg_m3=dried_density,
        fired_density_zero_shrink_kg_m3=rho_zero_shrink,
        fired_density_est_shrink_kg_m3=rho_est_shrink,
        fired_density_kg_m3=active_density,
        density_band_kg_m3=density_band,
        dry_mass_per_cast_m3_kg=dry_mass / cast_vol,
        water_liters_per_cast_m3=recipe.water_kg / cast_vol,
        intergranular_porosity=intergranular_phi,
        total_skeletal_porosity=skeletal_phi,
        characteristic_pore_mm=d_pore_mm,
        role_mass_shares=role_shares,
        mineral_volume_shares=min_vol_shares,
        conductivity=Conductivity(_K_TEMPS_K, tuple(k_nom_vals)),
        conductivity_lo=Conductivity(_K_TEMPS_K, tuple(k_lo_vals)),
        conductivity_hi=Conductivity(_K_TEMPS_K, tuple(k_hi_vals)),
        specific_heat=HeatCapacity(_CP_TEMPS_K, cp_vals),
        max_service_temperature_k=limit_k,
        limiting_ingredient_id=limit_ing_id,
        limiting_note=limit_note,
        free_water_kg_per_m3=free_w_m3,
        structural_loi_water_kg_per_m3=loi_w_m3,
        first_firing_water_evap_mj_per_m3=water_evap_mj_m3,
        first_firing_dehydroxylation_mj_per_m3=dehydrox_mj_m3,
        organic_burnout_kg_per_m3=org_m3,
        organic_heat_mj_per_m3=org_mj_m3,
        stoichiometric_air_kg_per_m3=stoich_air_m3,
        clay_free_quartz_share=clay_free_quartz_kg / dry_mass,
        cement_fe2o3_max=cement_fe2o3_max,
        calcined_cao_to_al2o3=calcined_cao_to_al2o3,
        biogenic_silica_share=biogenic_silica_kg / dry_mass,
        sodium_silicate_share=sodium_silicate_kg / dry_mass,
        batch_cost_usd=cost_batch,
        cost_per_cast_m3_usd=cost_m3,
        steps=steps,
    )


def solve_in_situ_clay_wall_zones(
    recipe: CastableRecipe,
    thickness_m: float,
    hot_face_k: float,
    ambient_k: float = 298.15,
    *,
    sinter_threshold_k: float = CLAY_SINTER_K,
    duration_hours: float | None = None,
) -> tuple[tuple[Layer, ...], float]:
    """Split an in-situ raw-clay or clay-grog wall into sintered and unsintered zones.

    When raw bagged fireclay + water (or 50/50 clay-sand) is fired from the inside, only the inner
    skin exceeding ``sinter_threshold_k`` (~1000 °C) sinters and densifies, while the cooler outer
    wall remains dehydrated unsintered clay (Campus Galli 4-TC experiment, masonry-materials.md
    §4a.6 & §4b.1).

    - ``duration_hours=None`` (default) solves the asymptotic multi-day Kirchhoff steady-state
      upper bound (e.g. ``anagama-hole`` soaked for weeks).
    - ``duration_hours > 0`` runs a 1D ``TransientWall`` linear ramp from ``ambient_k`` to
      ``hot_face_k`` over ``duration_hours`` on the unsintered wall to find the single-firing
      ``sinter_threshold_k`` isotherm depth (note: without drying/dehydroxylation latent heat).
    """
    if thickness_m <= 0.0:
        raise CastableError(f"wall thickness must be > 0 m, got {thickness_m}")
    sint_model = model_castable_mix(
        CastableRecipe(
            id=f"{recipe.id}-sintered",
            name=f"{recipe.name} (sintered hot zone)",
            parts=recipe.parts,
            water_kg=recipe.water_kg,
            foam_pct=recipe.foam_pct,
            measured=recipe.measured,
            firing_state="sintered",
        )
    )
    unsint_model = model_castable_mix(
        CastableRecipe(
            id=f"{recipe.id}-unsintered",
            name=f"{recipe.name} (unsintered backing zone)",
            parts=recipe.parts,
            water_kg=recipe.water_kg,
            foam_pct=recipe.foam_pct,
            measured=None,
            firing_state="unsintered",
        )
    )
    if hot_face_k <= sinter_threshold_k:
        return (unsint_model.to_layer(thickness_m),), 0.0

    ext_surface = StillAirSurface("vertical", 1.0, 0.90)
    if duration_hours is not None:
        if duration_hours <= 0.0:
            raise CastableError(f"duration_hours must be > 0, got {duration_hours}")
        tw = TransientWall(
            layers=[unsint_model.to_layer(thickness_m)],
            surface=ext_surface,
            t_ambient=ambient_k,
            t_initial=ambient_k,
        )
        dt = 600.0
        n_steps = max(1, math.ceil(duration_hours * 3600.0 / dt))
        step_dt = duration_hours * 3600.0 / n_steps
        for idx in range(1, n_steps + 1):
            t_ch = ambient_k + (idx / n_steps) * (hot_face_k - ambient_k)
            res = tw.prepare(step_dt)(t_ch)
            tw.commit(t_ch, res.surface)
        temps = tw.temperatures
        sinter_depth = 0.0
        for cell_idx, cell_t in enumerate(temps):
            if cell_t >= sinter_threshold_k:
                sinter_depth = float(tw.edges[cell_idx + 1])
            else:
                break
    else:
        # Self-consistent 1D Kirchhoff steady-state split at T_interface = sinter_threshold_k
        sinter_depth = 0.25 * thickness_m
        for _ in range(12):
            d1 = min(max(sinter_depth, 1e-4 * thickness_m), 0.9999 * thickness_m)
            d2 = thickness_m - d1
            sol = solve_wall(
                [
                    Slab("sintered", d1, sint_model.conductivity),
                    Slab("unsintered", d2, unsint_model.conductivity),
                ],
                t_inside=hot_face_k,
                t_ambient=ambient_k,
                surface=ext_surface,
            )
            t_cold = sol.surface
            if t_cold >= sinter_threshold_k:
                return (sint_model.to_layer(thickness_m),), thickness_m
            i_sint = sint_model.conductivity.integral(sinter_threshold_k, hot_face_k)
            i_unsint = unsint_model.conductivity.integral(t_cold, sinter_threshold_k)
            sinter_depth = thickness_m * i_sint / (i_sint + i_unsint)

    sinter_depth = min(max(sinter_depth, 0.0), thickness_m)
    if sinter_depth < 1e-3:
        return (unsint_model.to_layer(thickness_m),), 0.0
    if thickness_m - sinter_depth < 1e-3:
        return (sint_model.to_layer(thickness_m),), thickness_m
    return (
        sint_model.to_layer(sinter_depth),
        unsint_model.to_layer(thickness_m - sinter_depth),
    ), sinter_depth


# ---- Evaluable ADR 0013 Check Sheets & Engineering Checks -----------------------------------


def burnout_exotherm_sheet(
    *,
    mix_id: str,
    organic_mass_kg: float,
    wall_loss_at_burnout_w: float,
    burnout_window_hours: float = 11.16,
    hhv_mj_per_kg: float = ORGANIC_HHV_J_PER_KG / 1e6,
) -> Check:
    """ADR 0013 evaluable check sheet comparing organic burnout heat rate against kiln heat loss."""
    s = Sheet(
        f"castable.burnout.{mix_id}",
        f"Organic burnout exotherm vs wall heat loss ({mix_id})",
        reference="castables.md §7 [S51], §8.2 (HWI UR-14)",
    )
    s.given(
        "m_org", "total organic burnout mass in lining", Q_(organic_mass_kg, "kg"), source="recipe"
    )
    s.given(
        "h_comb",
        "effective organic heat of combustion",
        Q_(hhv_mj_per_kg, "MJ/kg"),
        source="castables.md §7 [S51]; v2/heat/sources.py [W2]/[W3]",
    )
    s.given(
        "t_win",
        "time spent traversing 240–550 °C burnout window",
        Q_(burnout_window_hours, "hour"),
        source="HWI UR-14 dry-out ramp",
    )
    s.let("E_org", "total organic combustion energy", "m_org * h_comb", "MJ")
    s.let("P_org", "mean burnout heat release rate", "E_org / t_win", "kW")
    s.given(
        "Q_loss",
        "kiln wall heat loss around 400 °C",
        Q_(max(wall_loss_at_burnout_w, 100.0) / 1000.0, "kW"),
        source="steady wall conduction",
    )
    s.require("P_org", "<=", "Q_loss", level="warning")
    s.lever("t_win", Q_(0.5, "hour"), Q_(120.0, "hour"))
    s.agrees(
        "P_org",
        Q_(organic_mass_kg * hhv_mj_per_kg * 1e6 / (burnout_window_hours * 3600.0), "W"),
    )
    return s.check()


def service_limit_sheet(
    *,
    mix_id: str,
    ingredient_id: str,
    exposure_temp_k: float,
    limit_temp_k: float,
    source: str,
) -> Check:
    """ADR 0013 evaluable check sheet for castable ingredient temperature limit."""
    s = Sheet(
        f"castable.limit.{mix_id}.{ingredient_id}",
        f"Ingredient temperature limit ({ingredient_id} in {mix_id})",
        reference=source,
    )
    s.given(
        "T_hot",
        "peak temperature entering this layer",
        Q_(exposure_temp_k, "K"),
        source="wall thermal profile",
    )
    s.given("T_lim", f"max service limit of {ingredient_id}", Q_(limit_temp_k, "K"), source=source)
    s.given("dT_m", "recommended 50 K service margin", Q_(50.0, "K"), source="v2/checks.py")
    s.let("T_warn", "warning threshold temperature", "T_lim - dT_m", "K")
    s.require("T_hot", "<=", "T_lim", level="error")
    s.require("T_hot", "<=", "T_warn", level="warning")
    s.lever("T_hot", Q_(300.0, "K"), Q_(2100.0, "K"))
    return s.check()


def check_castable_layer(
    model: CastableModel,
    *,
    location: str,
    hot_side_k: float,
    cold_side_k: float,
    cast_volume_m3: float | None = None,
    wall_loss_at_400c_w: float | None = None,
    atmosphere: str | None = None,
) -> tuple[CastableFinding, ...]:
    """Run thermochemical, structural-bond, shrinkage, and burnout checks on one castable layer."""
    findings: list[CastableFinding] = []
    mix_id = model.recipe.id
    catalog = ingredients()
    hot_c_all = hot_side_k - 273.15

    # 1. Ingredient service temperature limit check against hot_side_k of THIS layer!
    if model.max_service_temperature_k is not None and model.limiting_ingredient_id is not None:
        lim_ing = catalog[model.limiting_ingredient_id]
        lim_k = model.max_service_temperature_k
        chk = service_limit_sheet(
            mix_id=mix_id,
            ingredient_id=lim_ing.id,
            exposure_temp_k=hot_side_k,
            limit_temp_k=lim_k,
            source=lim_ing.source,
        )
        hot_c = hot_side_k - 273.15
        lim_c = lim_k - 273.15
        extra = f" ({model.limiting_note})" if model.limiting_note else ""
        if hot_side_k > lim_k:
            findings.append(
                CastableFinding(
                    code="CASTABLE_SERVICE_LIMIT",
                    severity="error",
                    title=f"Ingredient temperature limit exceeded in {mix_id} ({lim_ing.id})",
                    detail=(
                        f"Layer {location} exposes {mix_id!r} to {hot_c:.0f} °C "
                        f"({hot_side_k:.1f} K), exceeding {lim_ing.name} limit "
                        f"{lim_c:.0f} °C ({lim_k:.1f} K){extra}."
                    ),
                    metric=f"{hot_c:.0f} °C > {lim_c:.0f} °C",
                    reference=lim_ing.source,
                    check=chk,
                )
            )
        elif hot_side_k > lim_k - 50.0:
            findings.append(
                CastableFinding(
                    code="CASTABLE_SERVICE_MARGIN",
                    severity="warning",
                    title=f"Narrow service margin in {mix_id} ({lim_ing.id})",
                    detail=(
                        f"Layer {location} exposes {mix_id!r} to {hot_c:.0f} °C, within "
                        f"{lim_k - hot_side_k:.0f} K of {lim_ing.name} limit {lim_c:.0f} °C{extra}."
                    ),
                    metric=f"margin={lim_k - hot_side_k:.0f} K (< 50 K)",
                    reference=lim_ing.source,
                    check=chk,
                )
            )
    elif hot_side_k > CLAY_SINTER_K:
        findings.append(
            CastableFinding(
                code="CASTABLE_UNKNOWN_SERVICE_LIMIT",
                severity="warning",
                title=f"No sourced service limit for {mix_id} at {hot_c_all:.0f} °C",
                detail=(
                    f"Mix {mix_id!r} on {location} reaches {hot_c_all:.0f} °C, but no constituent "
                    "carries a manufacturer castable service limit (e.g. Greenstripe PCE in °C and "
                    "Secar 71 castable limits are NOT FOUND). Fire ASTM C865 test bars first."
                ),
                metric=f"T_hot={hot_c_all:.0f} °C, limit=unknown",
                reference="ADR 0009; castables.md §11a, §13.1–13.2",
            )
        )

    # 2. Binder "dead-zone" check (500 °C organic burnout to ~1000 °C clay sintering, zero cement).
    cement_share = model.role_mass_shares.get("cement", 0.0)
    clay_share = model.role_mass_shares.get("clay", 0.0)
    org_share = model.role_mass_shares.get("organic", 0.0)
    cold_c = cold_side_k - 273.15
    if cement_share < 0.03 and clay_share > 0.05 and cold_side_k < CLAY_SINTER_K:
        if org_share >= 0.02 and hot_side_k > ORGANIC_BURNOUT_END_K:
            findings.append(
                CastableFinding(
                    code="CASTABLE_BINDER_DEAD_ZONE",
                    severity="warning",
                    title=f"Unbonded mid-wall 'dead zone' (500–1000 °C) in {mix_id}",
                    detail=(
                        f"Layer {location} ({cold_c:.0f}..{hot_c_all:.0f} °C) uses organic "
                        f"green binder ({org_share * 100:.1f} wt%) with <3 wt% hydraulic "
                        "cement. Between ~500 °C (burnout complete) and ~1000 °C (clay sintering), "
                        "the mix loses cohesive bond; consider 5–10 wt% Secar 71 / Lumnite MG."
                    ),
                    metric=f"cement={cement_share * 100:.1f} wt%, T_cold={cold_c:.0f} °C",
                    reference="studio-castables.md §1 (light-castable5.txt); castables.md §11a",
                )
            )
        elif hot_side_k >= CLAY_SINTER_K and org_share < 0.02:
            findings.append(
                CastableFinding(
                    code="CASTABLE_IN_SITU_GRADED_WALL",
                    severity="info",
                    title=f"Two-zone ceramic bond gradient in {mix_id}",
                    detail=(
                        f"Layer {location} spans {hot_c_all:.0f} °C down to {cold_c:.0f} °C "
                        "with zero cement: only the inner hot zone (>1000 °C) sinters into "
                        "ceramic while the outer zone remains unsintered dry clay."
                    ),
                    metric=f"{cold_c:.0f}..{hot_c_all:.0f} °C",
                    reference=(
                        "masonry-materials.md §4a.6, §4b.1 (Campus Galli); studio-castables.md §2.2"
                    ),
                )
            )

    # 3. Monolithic shrinkage & unmeasured test-piece check.
    sh_eval = (
        abs(model.applied_linear_shrinkage_pct)
        if model.shrinkage_is_measured
        else abs(model.estimated_total_shrinkage_pct)
    )
    if sh_eval > 8.0:
        findings.append(
            CastableFinding(
                code="CASTABLE_SEVERE_SHRINKAGE",
                severity="error",
                title=f"Severe linear shrinkage (~{sh_eval:.1f}%) in {mix_id}",
                detail=(
                    f"Mix {mix_id!r} on {location} has ~{sh_eval:.1f}% total wet-to-fired linear "
                    "shrinkage (typical of untempered bagged fireclay + water), which causes "
                    "through-wall mud-cracking in monolithic pours without >=40–60 wt% grog/sand."
                ),
                metric=f"shrinkage={sh_eval:.1f}% (> 8%)",
                reference="studio-castables.md §2.2; castables-minerals.md §7",
            )
        )
    elif not model.shrinkage_is_measured:
        findings.append(
            CastableFinding(
                code="CASTABLE_SHRINKAGE_UNMEASURED",
                severity="warning",
                title=f"Unmeasured firing shrinkage on custom mix {mix_id}",
                detail=(
                    f"Mix {mix_id!r} on {location} has no measured test-bar shrinkage "
                    f"(estimated ~{model.estimated_total_shrinkage_pct:.1f}%, density band "
                    f"{model.density_band_kg_m3.lo:.0f}..{model.density_band_kg_m3.hi:.0f} kg/m³). "
                    "Cast, dry, and fire test bars to service temperature before full pouring."
                ),
                metric=f"est_shrinkage={model.estimated_total_shrinkage_pct:.1f}%",
                reference="ASTM C113 / C865 [S68], [S69]; Science Review M3",
            )
        )

    # 4. Free quartz + calcium aluminate / Portland cement incompatibility check.
    coarse_quartz = model.role_mass_shares.get("quartz", 0.0)
    total_free_quartz = coarse_quartz + model.clay_free_quartz_share
    if cement_share >= 0.03:
        if coarse_quartz >= 0.05 and hot_side_k > QUARTZ_INVERSION_K:
            findings.append(
                CastableFinding(
                    code="CASTABLE_QUARTZ_CAC_INCOMPATIBLE",
                    severity="warning",
                    title=f"Silica sand + cement thermal-shock & fluxing risk in {mix_id}",
                    detail=(
                        f"Mix {mix_id!r} on {location} combines {coarse_quartz * 100:.1f} wt% "
                        f"coarse quartz with {cement_share * 100:.1f} wt% cement at "
                        f"{hot_c_all:.0f} °C: quartz jumps +0.9% vol at 573 °C (HWI PR-18) "
                        "and forms low-melting CaO–Al₂O₃–SiO₂ liquids. Substitute calcined grog."
                    ),
                    metric=f"quartz={coarse_quartz * 100:.1f} wt%",
                    reference="hwi-handbook.md §2.8; castables.md §3",
                )
            )
        elif total_free_quartz >= 0.05 and (
            (
                (model.cement_fe2o3_max >= 0.05 or model.calcined_cao_to_al2o3 > 0.55)
                and hot_side_k > CAS_IMPURE_FLUX_K
            )
            or hot_side_k > CAS_MULLITE_EUTECTIC_K
        ):
            findings.append(
                CastableFinding(
                    code="CASTABLE_QUARTZ_CAC_INCOMPATIBLE",
                    severity="warning",
                    title=f"Clay-borne quartz + cement eutectic fluxing risk in {mix_id}",
                    detail=(
                        f"Mix {mix_id!r} on {location} combines ~{total_free_quartz * 100:.1f} wt% "
                        f"free quartz (including clay-borne fines) with "
                        f"{cement_share * 100:.1f} wt% cement at {hot_c_all:.0f} °C, entering the "
                        "low-solidus CASF (~1150 °C) or mullite–anorthite–silica (1345 °C) "
                        "melting region."
                    ),
                    metric=f"free_quartz={total_free_quartz * 100:.1f} wt%",
                    reference="Osborn & Muan 1960; castables.md §13.1 [S60], §13.3 [S65]",
                )
            )

    # 5. Reducing-atmosphere CO disintegration on high-iron CAC (ASTM C288).
    if (
        atmosphere == "reduction"
        and model.cement_fe2o3_max >= 0.05
        and hot_side_k > REDUCTION_FE_ONSET_K
    ):
        findings.append(
            CastableFinding(
                code="CASTABLE_REDUCTION_IRON_ATTACK",
                severity="warning",
                title=f"High-iron CAC in reducing atmosphere ({mix_id})",
                detail=(
                    f"Layer {location} exposes high-iron calcium aluminate cement "
                    f"(Fe₂O₃ ≈ {model.cement_fe2o3_max * 100:.0f}%) to a reducing atmosphere above "
                    "400 °C. Iron oxide catalyzes the Boudouard reaction (2 CO → CO₂ + C) around "
                    "450–500 °C, causing carbon-deposition spalling; use low-iron Secar 71."
                ),
                metric=f"Fe2O3={model.cement_fe2o3_max * 100:.0f}%, reduction",
                reference="castables.md §5.1 [S11], §13.3 [S65]; ASTM C288",
            )
        )

    # 6. Biogenic rice-hull silica cristobalite crystallization & IARC Group 1 hazard.
    if model.biogenic_silica_share >= 0.02 and hot_side_k > CRISTOBALITE_ONSET_K:
        findings.append(
            CastableFinding(
                code="CASTABLE_CRISTOBALITE_HAZARD",
                severity="warning",
                title=f"Cristobalite crystallization & dust hazard in {mix_id}",
                detail=(
                    f"Mix {mix_id!r} on {location} holds "
                    f"{model.biogenic_silica_share * 100:.1f} wt% biogenic rice-hull silica "
                    f"heated to {hot_c_all:.0f} °C (> 800 °C). Residual K₂O catalyzes "
                    "cristobalite/tridymite growth above 800–900 °C, creating an "
                    "IARC Group 1 respirable dust hazard and 220–267 °C inversion spalling."
                ),
                metric=f"biogenic={model.biogenic_silica_share * 100:.1f} wt%",
                reference="Shinohara & Kohyama 2004 [S118]; IARC Group 1; HWI PR-18",
            )
        )

    # 7. Sub-threshold sodium silicate Na2O-SiO2 binary eutectic fluxing warning.
    if 0.005 <= model.sodium_silicate_share < 0.02 and hot_side_k > NA2O_SIO2_EUTECTIC_K:
        findings.append(
            CastableFinding(
                code="CASTABLE_ALKALI_FLUX",
                severity="warning",
                title=f"Sodium silicate alkali-fluxing liquid onset in {mix_id}",
                detail=(
                    f"Mix {mix_id!r} on {location} contains "
                    f"{model.sodium_silicate_share * 100:.2f} wt% sodium silicate solids at "
                    f"{hot_c_all:.0f} °C (> 790 °C Na₂O–SiO₂ eutectic)."
                ),
                metric=f"sodium_silicate={model.sodium_silicate_share * 100:.2f} wt%",
                reference="hwi-figures-properties.md Fig 3; studio-castables.md §3 [S104]",
            )
        )

    # 8. Inactive kyanite in cool backup layers.
    kyanite_share = model.role_mass_shares.get("kyanite", 0.0)
    if kyanite_share > 0.01 and hot_side_k < KYANITE_ACTIVATION_K:
        findings.append(
            CastableFinding(
                code="CASTABLE_KYANITE_INACTIVE",
                severity="info",
                title=f"Kyanite below mullitization threshold in {mix_id}",
                detail=(
                    f"Mix {mix_id!r} on {location} peaks at {hot_c_all:.0f} °C (< 1200 °C), "
                    "so raw kyanite remains unconverted inert grain without providing expansion."
                ),
                metric=f"T_peak={hot_side_k - 273.15:.0f} °C < 1200 °C",
                reference="castables-minerals.md §1.1 [S19]; studio-castables.md §1",
            )
        )

    # 9. Excess soluble dextrin (>3 wt%) migration / CAC retardation warning.
    dextrin_mass = sum(p.mass_kg for p in model.recipe.parts if p.ingredient == "dextrin")
    dextrin_share = dextrin_mass / model.dry_mass_kg
    if dextrin_share > 0.03:
        findings.append(
            CastableFinding(
                code="CASTABLE_DEXTRIN_MIGRATION",
                severity="warning",
                title=f"High soluble dextrin ({dextrin_share * 100:.1f} wt%) in {mix_id}",
                detail=(
                    f"Mix {mix_id!r} contains {dextrin_share * 100:.1f} wt% water-soluble dextrin "
                    "(normal green-strength dosage is 1–2 wt%): excess dextrin migrates to the "
                    "drying surface to form a hard crust and retards hydraulic cement hydration."
                ),
                metric=f"dextrin={dextrin_share * 100:.1f} wt% (> 3 wt%)",
                reference="studio-castables.md §1 (light-castable5.txt)",
            )
        )

    # 10. First-firing organic burnout exotherm check (ADR 0013 Sheet).
    if (
        cast_volume_m3 is not None
        and cast_volume_m3 > 0.0
        and model.organic_burnout_kg_per_m3 > 1.0
        and hot_side_k > 573.15
    ):
        org_kg = model.organic_burnout_kg_per_m3 * cast_volume_m3
        eff_hhv_mj = model.organic_heat_mj_per_m3 / model.organic_burnout_kg_per_m3
        stoich_air_kg = model.stoichiometric_air_kg_per_m3 * cast_volume_m3
        has_secar = any(p.ingredient == "secar-71" for p in model.recipe.parts if p.mass_kg > 0)
        dense_low_perm = (has_secar and model.total_skeletal_porosity < 0.45) or (
            clay_share >= 0.40 and model.total_skeletal_porosity < 0.40
        )
        ramp_k_h = (30.0 * 5.0 / 9.0) if dense_low_perm else (50.0 * 5.0 / 9.0)
        burn_window_h = _BURNOUT_SPAN_K / ramp_k_h
        loss_w = wall_loss_at_400c_w if wall_loss_at_400c_w is not None else 2500.0
        chk_burn = burnout_exotherm_sheet(
            mix_id=mix_id,
            organic_mass_kg=org_kg,
            wall_loss_at_burnout_w=loss_w,
            burnout_window_hours=burn_window_h,
            hhv_mj_per_kg=eff_hhv_mj,
        )
        if chk_burn.status != "pass":
            p_kw = (org_kg * eff_hhv_mj * 1e6) / (burn_window_h * 3600.0 * 1000.0)
            findings.append(
                CastableFinding(
                    code="CASTABLE_BURNOUT_EXOTHERM",
                    severity="warning",
                    title=f"First-firing organic burnout exotherm in {mix_id}",
                    detail=(
                        f"Placement {location} holds {org_kg:.1f} kg of combustible organics "
                        f"({org_kg * eff_hhv_mj:.0f} MJ; {stoich_air_kg:.0f} kg stoich. air; "
                        f"~{p_kw:.1f} kW over {burn_window_h:.1f} h UR-14 window vs "
                        f"{loss_w / 1000.0:.1f} kW wall loss; {chk_burn.solve}). "
                        "Throttle air supply between 240 and 550 °C on first firing."
                    ),
                    metric=f"{p_kw:.1f} kW > {loss_w / 1000.0:.1f} kW",
                    reference="castables.md §7 [S51], §8.2 (HWI UR-14)",
                    check=chk_burn,
                )
            )

    return tuple(findings)


# ---- Reference Catalog of Cited Studio & Vernacular Recipes ---------------------------------


@cache
def studio_recipes() -> dict[str, CastableRecipe]:
    """Return cited home, vernacular, and studio castable recipes ordered from raw clay to CAC."""
    entries = (
        # Stage 1: Bagged Fireclay + Water
        CastableRecipe.bagged_fireclay_and_water("greenstripe", water_fraction_of_dry=0.25),
        CastableRecipe.bagged_fireclay_and_water("hawthorn-bond", water_fraction_of_dry=0.25),
        CastableRecipe.bagged_fireclay_and_water("lincoln-60", water_fraction_of_dry=0.25),
        CastableRecipe.bagged_fireclay_and_water("epk-kaolin", water_fraction_of_dry=0.28),
        CastableRecipe.bagged_fireclay_and_water("goldart", water_fraction_of_dry=0.24),
        # Stage 2: Clay-Bonded Vernacular, Ramming & Burnout Mixes
        CastableRecipe.from_quantities(
            id="hotchkiss-50-50-clay-sand",
            name="Hotchkiss 50/50 Lincoln 60 fireclay + silica sand raw block",
            parts=(("lincoln-60", "25 lb"), ("silica-sand", "25 lb")),
            water="8.5 lb",
            source="masonry-materials.md §4a.1; studio-castables.md §4",
        ),
        CastableRecipe.from_quantities(
            id="olsen-60-40-clay-grog",
            name="Olsen 60/40 plastic fireclay + firebrick grog ramming mix",
            parts=(("greenstripe", "30 lb"), ("firebrick-grog", "20 lb")),
            water="8.5 lb",
            source="olsen-kilns.md §3 (The Kiln Book pp. 24–38)",
        ),
        CastableRecipe.from_quantities(
            id="sawdust-burnout-clay-grog",
            name="Sawdust-burnout studio DIY IFB body (20 wt% wood flour)",
            parts=(("greenstripe", "25 lb"), ("firebrick-grog", "15 lb"), ("wood-flour", "10 lb")),
            water="17.5 lb",
            source="studio-castables.md §4 (light-castable.txt; US 3,309,210A)",
        ),
        CastableRecipe.from_quantities(
            id="gregory-paperclay-refractory",
            name="Refractory paperclay monolithic shell (10 wt% cellulose pulp)",
            parts=(("greenstripe", "32.5 lb"), ("molochite", "12.5 lb"), ("newsprint", "5 lb")),
            water="18 lb",
            source="studio-castables.md §4 [S106] (Gregory / Gault)",
        ),
        # Stage 3: Owner's Surfactant-Foamed Dextrin vs Hydraulic-Set Upgrades
        CastableRecipe.from_quantities(
            id="diy-foamed-dextrin-hot-face",
            name="Owner's foamed CE70 + Greenstripe + Kyanite + Dextrin hot face ('K26 type')",
            parts=(
                ("mulcoa-70", "26 lb"),
                ("greenstripe", "15 lb"),
                ("kyanite", "4 lb"),
                ("dextrin", "5 lb"),
            ),
            water="12 lb",
            foam_pct=55.0,
            source="castables/dense-castable.txt:779; example-diy-castable-test-kiln.yaml",
        ),
        CastableRecipe.from_quantities(
            id="diy-foamed-dextrin-backup",
            name="Owner's foamed Greenstripe + CE70 + Dextrin + Newsprint backup ('K16 type')",
            parts=(
                ("mulcoa-70", "15 lb"),
                ("greenstripe", "25 lb"),
                ("kyanite", "5 lb"),
                ("dextrin", "5 lb"),
                ("newsprint", "0.25 lb"),
            ),
            water="14.5 lb",
            foam_pct=60.0,
            source="castables/light-castable4.txt:82; example-diy-castable-test-kiln.yaml",
        ),
        CastableRecipe.from_quantities(
            id="diy-foamed-secar71-hot-face",
            name="Hydraulic-set foamed CE70 + Greenstripe + 5.5% Secar 71 hot face",
            parts=(
                ("mulcoa-70", "28 lb"),
                ("greenstripe", "18.25 lb"),
                ("secar-71", "2.75 lb"),
                ("dextrin", "1 lb"),
            ),
            water="12.5 lb",
            foam_pct=55.0,
            source="castables/light-castable5.txt; studio-castables.md §4",
        ),
        CastableRecipe.from_quantities(
            id="diy-foamed-lumnite-backup",
            name="Hydraulic-set foamed Greenstripe + CE70 + 10% Lumnite MG backup",
            parts=(
                ("mulcoa-70", "16 lb"),
                ("greenstripe", "28 lb"),
                ("lumnite-mg", "5 lb"),
                ("dextrin", "1 lb"),
                ("newsprint", "0.25 lb"),
            ),
            water="14.5 lb",
            foam_pct=60.0,
            source="castables/light-castable5.txt; studio-castables.md §4",
        ),
        # Stage 4: Studio CAC Dense, Crushed-IFB, Bubble-Alumina, Rice-Hull & Perlite Mixes
        CastableRecipe.from_quantities(
            id="studio-dense-secar71-mullite",
            name="Studio dense Cone 10+ burner-port/arch castable (Secar 71 + Mulcoa 70 + Kyanite)",
            parts=(
                ("mulcoa-70", "32.5 lb"),
                ("calcined-kaolin", "7.5 lb"),
                ("secar-71", "7.5 lb"),
                ("kyanite", "2.5 lb"),
            ),
            water="6.25 lb",
            source="studio-castables.md §4 (4a)",
        ),
        CastableRecipe.from_quantities(
            id="studio-insulating-crushed-k26",
            name="Studio Cone 10 zero-burnout insulating castable (Crushed K-26 IFB + Secar 71)",
            parts=(
                ("crushed-ifb-k26", "37.5 lb"),
                ("secar-71", "10 lb"),
                ("greenstripe", "2.5 lb"),
            ),
            water="13 lb",
            source="studio-castables.md §4 (4b); dense-castable.txt",
        ),
        CastableRecipe.from_quantities(
            id="studio-bubble-alumina-hot-face",
            name="Studio hollow-sphere insulating hot face (Bubble Alumina + Secar 71)",
            parts=(
                ("bubble-alumina", "37.5 lb"),
                ("secar-71", "10 lb"),
                ("calcined-kaolin", "2.5 lb"),
            ),
            water="9 lb",
            source="studio-castables.md §4 (4b); castables.md §17.1 [S94]",
        ),
        CastableRecipe.from_quantities(
            id="studio-rice-hull-ash-insulating",
            name="Studio biogenic silica insulating castable (Rice Hull Ash + Secar 71)",
            parts=(
                ("rice-hull-ash", "25 lb"),
                ("greenstripe", "15 lb"),
                ("secar-71", "10 lb"),
            ),
            water="18 lb",
            source="studio-castables.md §3 [S27], [S102]",
        ),
        CastableRecipe.from_quantities(
            id="pitelka-perlite-portland-overcoat",
            name="Vince Pitelka 6:2:1:1 over-arch perlite-Portland cold backup (<371 °C)",
            parts=(
                ("perlite", "6.2 lb", "0.32 g/cm**3"),
                ("greenstripe", "19.4 lb"),
                ("silica-sand", "12.3 lb"),
                ("portland-cement", "12.1 lb"),
            ),
            water="14 lb",
            source="studio-castables.md §4 (4c) [S105]; ASTM C332; hwi-handbook.md Table UR-19",
        ),
        CastableRecipe.from_quantities(
            id="backyard-foundry-3344-perlite",
            name="Backyard Foundry 3:3:4:4 CAC-grog-perlite-fireclay mix (<871 °C)",
            parts=(
                ("lumnite-mg", "13.7 lb"),
                ("firebrick-grog", "15.2 lb"),
                ("perlite", "2.0 lb", "0.32 g/cm**3"),
                ("greenstripe", "19.1 lb"),
            ),
            water="11.5 lb",
            source="studio-castables.md §4 (4d) [S107]; ASTM C332",
        ),
        CastableRecipe.from_quantities(
            id="studio-vermiculite-cac-backup",
            name="Exfoliated vermiculite + Lumnite MG backup overcoat (<1000 °C)",
            parts=(
                ("vermiculite", "12 lb", "0.25 g/cm**3"),
                ("lumnite-mg", "25 lb"),
                ("greenstripe", "13 lb"),
            ),
            water="20 lb",
            source="studio-castables.md §4 (4e); castables.md §17.1 [S93]",
        ),
    )
    return {r.id: r for r in entries}


__all__ = [
    "ASTM_C401_DENSE_MIN_KG_M3",
    "CLAY_SINTER_K",
    "KYANITE_ACTIVATION_K",
    "MAX_SINGLE_LAYER_DRYOUT_M",
    "ORGANIC_HHV_J_PER_KG",
    "ORGANIC_STOICH_AIR_KG_PER_KG",
    "SIGMA_SB",
    "US_QUART_M3",
    "WOOD_HHV_J_PER_KG",
    "WOOD_STOICH_AIR_KG_PER_KG",
    "CastableError",
    "CastableFinding",
    "CastableModel",
    "CastableRecipe",
    "DryoutSchedule",
    "FiringState",
    "MeasuredMix",
    "MixPart",
    "MorphologyRegime",
    "air_conductivity_w_mk",
    "bruggeman_dem_k",
    "burnout_exotherm_sheet",
    "check_castable_layer",
    "mineral_solid_conductivity_w_mk",
    "model_castable_mix",
    "pore_wall_emissivity",
    "service_limit_sheet",
    "solve_in_situ_clay_wall_zones",
    "studio_recipes",
]
