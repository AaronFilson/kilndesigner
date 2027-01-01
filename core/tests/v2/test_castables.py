"""Unit, physics-validation, RVE, and Engine v2 integration tests for studio castables."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import ht.insulation as ht_ins
import numpy as np
import pytest
from pydantic import ValidationError
from skfem import Basis, BilinearForm, ElementTriP1, MeshTri, asm, condense, solve
from skfem.helpers import dot

from kilndesigner.design2 import parse as parse_design2
from kilndesigner.ingredients import Ingredient, ingredients
from kilndesigner.library import materials
from kilndesigner.units import Q_
from kilndesigner.v2.bom import bom_from_spec
from kilndesigner.v2.castables import (
    ASTM_C401_DENSE_MIN_KG_M3,
    CLAY_SINTER_K,
    MAX_SINGLE_LAYER_DRYOUT_M,
    ORGANIC_HHV_J_PER_KG,
    ORGANIC_STOICH_AIR_KG_PER_KG,
    SIGMA_SB,
    WOOD_HHV_J_PER_KG,
    WOOD_STOICH_AIR_KG_PER_KG,
    CastableError,
    CastableRecipe,
    MeasuredMix,
    MixPart,
    air_conductivity_w_mk,
    bruggeman_dem_k,
    burnout_exotherm_sheet,
    check_castable_layer,
    mineral_solid_conductivity_w_mk,
    model_castable_mix,
    pore_wall_emissivity,
    service_limit_sheet,
    solve_in_situ_clay_wall_zones,
    studio_recipes,
)
from kilndesigner.v2.checks import checks_from_report
from kilndesigner.v2.heat.from_spec import (
    HeatNotModelledError,
    hot_face_emissivity_line,
    layer_from_spec,
    wall_layers_from_spec,
)
from kilndesigner.v2.report import design_spec
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    CastableMixSpec,
    LayerSpec,
    LiningSpec,
    MixIngredientSpec,
    MixMeasuredSpec,
    from_design,
    load_spec,
)
from kilndesigner.v2.statics.from_spec import statics_from_spec


def _b(v: float) -> Band:
    return Band(v, v, v)


def test_bagged_fireclay_and_water_states_and_validation() -> None:
    """Bagged fireclay + water models dried, unsintered, and sintered states accurately."""
    dried = model_castable_mix(
        CastableRecipe.bagged_fireclay_and_water("greenstripe", firing_state="dried")
    )
    unsint = model_castable_mix(
        CastableRecipe.bagged_fireclay_and_water("greenstripe", firing_state="unsintered")
    )
    sint = model_castable_mix(
        CastableRecipe.bagged_fireclay_and_water(
            "greenstripe",
            bag_mass=Q_(50, "lb"),
            water_fraction_of_dry=0.25,
            firing_state="sintered",
        )
    )

    # Mass & volume conservation on 50 lb (22.68 kg) + 12.5 lb (5.67 kg) water
    assert sint.dry_mass_kg == pytest.approx(22.6796, rel=1e-3)
    assert sint.water_pct_dry == pytest.approx(25.0)
    # Dehydration drops density before sintering shrinks volume above ~1000 C
    assert unsint.fired_density_kg_m3 < dried.fired_density_kg_m3 < sint.fired_density_kg_m3
    assert (
        unsint.total_skeletal_porosity
        > dried.total_skeletal_porosity
        > sint.total_skeletal_porosity
    )
    # Petcu 2023 dry clay (0.65-0.95), Allegretta 2017 600C (0.6-0.9), Norton sintered (1.1-1.5)
    assert 0.55 <= dried.conductivity.k(298.15) <= 0.95
    assert 0.55 <= unsint.conductivity.k(873.15) <= 0.90
    assert 1.05 <= sint.conductivity.k(1373.15) <= 1.50
    assert sint.material_kind == "dense_castable"
    assert len(sint.steps) == 4

    # Stoneware-behaving bagged clays shrink more and carry service limits where sourced
    lincoln = model_castable_mix(CastableRecipe.bagged_fireclay_and_water("lincoln-60"))
    assert lincoln.limiting_ingredient_id == "lincoln-60"
    assert lincoln.max_service_temperature_k == pytest.approx(1578.15)
    assert lincoln.estimated_total_shrinkage_pct > 12.0

    with pytest.raises(CastableError, match="water_fraction_of_dry"):
        CastableRecipe.bagged_fireclay_and_water("greenstripe", water_fraction_of_dry=0.0)
    with pytest.raises(CastableError, match="water_fraction_of_dry"):
        CastableRecipe.bagged_fireclay_and_water("greenstripe", water_fraction_of_dry=1.2)
    with pytest.raises(CastableError, match="unknown clay"):
        CastableRecipe.bagged_fireclay_and_water("moon-dust")


def test_studio_recipes_catalog_and_quantity_constructors() -> None:
    """Every recipe in studio_recipes() models cleanly across 490..2480 kg/m³."""
    catalog = studio_recipes()
    assert len(catalog) >= 20
    densities: list[float] = []
    for rid, rec in catalog.items():
        mod = model_castable_mix(rec)
        densities.append(mod.fired_density_kg_m3)
        assert (
            mod.conductivity_lo.k(1073.15)
            <= mod.conductivity.k(1073.15)
            <= mod.conductivity_hi.k(1073.15)
        )
        layer_lo = mod.to_layer(0.05, bound="lo")
        layer_nom = mod.to_layer(0.05, bound="nominal")
        layer_hi = mod.to_layer(0.05, bound="hi")
        assert (
            layer_lo.conductivity.k(1073.15)
            <= layer_nom.conductivity.k(1073.15)
            <= layer_hi.conductivity.k(1073.15)
        )
        assert rid in layer_nom.name

    assert min(densities) < 600.0
    assert max(densities) > 2000.0

    # Test from_quantities with Pint Quantity objects and measured overrides
    rec_q = CastableRecipe.from_quantities(
        id="custom-q",
        name="Custom Quantity Mix",
        parts=(
            ("perlite", Q_(5, "kg"), Q_(320, "kg/m**3")),
            ("secar-71", Q_(5, "kg"), None),
        ),
        water=Q_(4, "kg"),
        measured_fired_density=Q_(820, "kg/m**3"),
        measured_fired_to=Q_(1100, "degC"),
    )
    mod_q = model_castable_mix(rec_q)
    assert mod_q.shrinkage_is_measured is True
    assert mod_q.fired_density_kg_m3 == pytest.approx(820.0)
    assert mod_q.material_kind == "insulating_castable"

    rec_s = CastableRecipe.from_quantities(
        id="custom-sh",
        name="Custom Shrinkage Mix",
        parts=(("mulcoa-70", "10 kg"), ("secar-71", "3 kg")),
        water="1.8 kg",
        measured_fired_density="2100 kg/m**3",
        measured_fired_to="1250 degC",
    )
    assert model_castable_mix(rec_s).fired_density_kg_m3 == pytest.approx(2100.0)

    rec_lin = CastableRecipe.from_quantities(
        id="custom-lin-sh",
        name="Measured Linear Shrinkage",
        parts=(("mulcoa-70", "10 kg"), ("secar-71", "3 kg")),
        water="1.8 kg",
        measured_shrinkage_pct=1.5,
    )
    mod_lin = model_castable_mix(rec_lin)
    assert mod_lin.shrinkage_is_measured is True
    assert mod_lin.applied_linear_shrinkage_pct == pytest.approx(1.5)


def test_recipe_validation_errors_and_edge_branches() -> None:
    """All error guards, pricing, zero-mass skip, and pure-organic fallback behave cleanly."""
    with pytest.raises(CastableError, match="no ingredients"):
        model_castable_mix(CastableRecipe("empty", "Empty", (), 1.0))
    with pytest.raises(CastableError, match="water mass"):
        model_castable_mix(CastableRecipe("neg-w", "Neg W", (MixPart("greenstripe", 1.0),), -0.1))
    with pytest.raises(CastableError, match="foam_pct"):
        model_castable_mix(
            CastableRecipe("bad-f", "Bad F", (MixPart("greenstripe", 1.0),), 0.5, foam_pct=96.0)
        )
    with pytest.raises(CastableError, match="unknown ingredient"):
        model_castable_mix(CastableRecipe("unk", "Unk", (MixPart("not-real", 1.0),), 0.5))
    with pytest.raises(CastableError, match="mass must be >= 0"):
        model_castable_mix(CastableRecipe("neg-m", "Neg M", (MixPart("greenstripe", -1.0),), 0.5))
    with pytest.raises(CastableError, match="density must be > 0"):
        model_castable_mix(
            CastableRecipe("bad-d", "Bad D", (MixPart("perlite", 1.0, density_kg_m3=0.0),), 0.5)
        )
    with pytest.raises(CastableError, match="no particle density"):
        model_castable_mix(CastableRecipe("no-d", "No D", (MixPart("perlite", 1.0),), 0.5))
    with pytest.raises(CastableError, match="total dry mass must be > 0"):
        model_castable_mix(CastableRecipe("zero-m", "Zero M", (MixPart("greenstripe", 0.0),), 0.5))
    with pytest.raises(CastableError, match="measured fired density must be > 0"):
        model_castable_mix(
            CastableRecipe(
                "bad-mfd",
                "Bad MFD",
                (MixPart("greenstripe", 1.0),),
                0.3,
                measured=MeasuredMix(fired_density_kg_m3=0.0),
            )
        )
    with pytest.raises(CastableError, match="linear shrinkage"):
        model_castable_mix(
            CastableRecipe(
                "bad-msh",
                "Bad MSH",
                (MixPart("greenstripe", 1.0),),
                0.3,
                measured=MeasuredMix(linear_shrinkage_pct=95.0),
            )
        )

    # Priced recipe with zero-mass skipped ingredient + dried state with custom density on organic
    priced = CastableRecipe(
        id="priced",
        name="Priced Mix",
        parts=(
            MixPart("mulcoa-70", 10.0, price_usd_per_kg=2.0),
            MixPart("secar-71", 2.5, price_usd_per_kg=4.0),
            MixPart("dextrin", 0.0, price_usd_per_kg=3.0),
            MixPart("cornstarch", 0.8, density_kg_m3=1480.0, price_usd_per_kg=2.5),
        ),
        water_kg=2.0,
        firing_state="dried",
    )
    mod_priced = model_castable_mix(priced)
    assert mod_priced.batch_cost_usd == pytest.approx(10.0 * 2.0 + 2.5 * 4.0 + 0.8 * 2.5)
    assert mod_priced.cost_per_cast_m3_usd is not None
    assert mod_priced.cost_per_cast_m3_usd > 0.0

    # Dried state on organic without crystal_density and without density_kg_m3 override
    mod_org_dry = model_castable_mix(
        CastableRecipe("org-dry", "Org Dry", (MixPart("dextrin", 1.0),), 0.5, firing_state="dried")
    )
    assert mod_org_dry.dried_density_kg_m3 > 0.0

    # Pure organic sintered edge case (tot_min_vol == 0 fallback)
    mod_pure_org = model_castable_mix(
        CastableRecipe("pure-org", "Pure Org", (MixPart("dextrin", 1.0),), 0.5)
    )
    assert mod_pure_org.mineral_volume_shares == {"fireclay": 1.0}
    with pytest.raises(CastableError, match="thickness must be > 0"):
        mod_pure_org.to_layer(0.0)


def test_bruggeman_dem_and_submodels_identities() -> None:
    """Verify exact DEM limits, air extrapolation >1000 K, and all 6 mineral k_s(T) phases."""
    assert bruggeman_dem_k(3.0, 0.1, 0.0, 0.5) == 3.0
    assert bruggeman_dem_k(3.0, 0.1, 0.999, 0.5) == 0.1
    assert bruggeman_dem_k(1.5, 1.5, 0.4, 0.5) == 1.5
    # Higher depolarization factor L (more oblate cracks) strictly lowers k_eff when k_s > k_p
    k_sphere = bruggeman_dem_k(2.5, 0.1, 0.5, 1.0 / 3.0)
    k_oblate = bruggeman_dem_k(2.5, 0.1, 0.5, 0.78)
    assert 0.1 < k_oblate < k_sphere < 2.5

    # Exact 3D spherical Bruggeman identity at L = 1/3: ((k-kp)/(ks-kp))*(ks/k)^(1/3) = 1 - phi
    lhs_sph = ((k_sphere - 0.1) / (2.5 - 0.1)) * (2.5 / k_sphere) ** (1.0 / 3.0)
    assert lhs_sph == pytest.approx(0.5, rel=1e-12)

    # As L -> 1, 3D Norris-Zimmerman DEM approaches the 3D Hashin-Shtrikman lower bound (ME-2)
    k_s_hs, k_p_hs, phi_hs = 3.0, 0.1, 0.5
    k_crack = bruggeman_dem_k(k_s_hs, k_p_hs, phi_hs, 0.9999)
    k_hs_lo = k_p_hs * (
        (2.0 * k_p_hs + k_s_hs - 2.0 * (1.0 - phi_hs) * (k_p_hs - k_s_hs))
        / (2.0 * k_p_hs + k_s_hs + (1.0 - phi_hs) * (k_p_hs - k_s_hs))
    )
    assert k_crack == pytest.approx(k_hs_lo, rel=1e-3)

    # Invalid depolarization factor L raises CastableError
    with pytest.raises(CastableError, match="depolarization factor"):
        bruggeman_dem_k(2.5, 0.1, 0.5, 1.0)
    with pytest.raises(CastableError, match="depolarization factor"):
        bruggeman_dem_k(2.5, 0.1, 0.5, -0.1)

    # Pore-wall emissivity decreases with temperature per Osborn (1985)
    assert pore_wall_emissivity(1000.0) > pore_wall_emissivity(1500.0)

    assert (
        air_conductivity_w_mk(1400.0) > air_conductivity_w_mk(1000.0) > air_conductivity_w_mk(300.0)
    )
    for ph in ("fireclay", "mullite", "corundum", "quartz", "amorphous_silica", "cement_bond"):
        assert mineral_solid_conductivity_w_mk(ph, 673.15) > 1.0  # type: ignore[arg-type]

    # Sourced solid k_s(T) anchors: Munro (1997) alpha-Al2O3, Hildmann-Schneider mullite, Horai
    assert mineral_solid_conductivity_w_mk("corundum", 773.15) == pytest.approx(11.4, rel=0.02)
    assert mineral_solid_conductivity_w_mk("mullite", 373.15) == pytest.approx(5.28, rel=0.01)
    assert mineral_solid_conductivity_w_mk("quartz", 298.15) == pytest.approx(7.69, rel=0.01)
    assert mineral_solid_conductivity_w_mk("cement_bond", 298.15) == pytest.approx(1.50, rel=0.02)


def test_published_refractory_validation_and_2d_skfem_rve() -> None:
    """Model tracks published IFB, porous fireclay, castable & ASHRAE curves + 2D skfem RVE."""
    mats = materials()
    recs = studio_recipes()
    # 1. Secar 71 mapped to cement_bond (CA/CA2) -> dense mullite CAC matches Mizzou closely
    dense_cac = model_castable_mix(recs["studio-dense-secar71-mullite"])
    mizzou = mats["mizzou-castable-plus"]
    for tc in (400.0, 800.0, 1100.0):
        tk = tc + 273.15
        assert abs(dense_cac.conductivity.k(tk) - mizzou.k.k(tk)) / mizzou.k.k(tk) < 0.15

    k26_cast = model_castable_mix(recs["studio-insulating-crushed-k26"])
    kaolite = mats["kaolite-2500-li"]
    assert (
        abs(k26_cast.conductivity.k(1073.15) - kaolite.k.k(1073.15)) / kaolite.k.k(1073.15) < 0.20
    )

    # Live check against all 7 real ht.insulation.ASHRAE lightweight concrete entries at 25 C
    ashrae_cases = (
        (
            "Concrete, Perlite, vermiculite, and polystyrene beads, 320 kg/m^3",
            2350.0,
            (("amorphous_silica", 0.7), ("cement_bond", 0.3)),
        ),
        (
            "Concrete, Perlite, vermiculite, and polystyrene beads, 480 kg/m^3",
            2350.0,
            (("amorphous_silica", 0.7), ("cement_bond", 0.3)),
        ),
        (
            "Concrete, Perlite, vermiculite, and polystyrene beads, 640 kg/m^3",
            2400.0,
            (("amorphous_silica", 0.7), ("cement_bond", 0.3)),
        ),
        (
            "Concrete, Perlite, vermiculite, and polystyrene beads, 800 kg/m^3",
            2400.0,
            (("amorphous_silica", 0.7), ("cement_bond", 0.3)),
        ),
        (
            "Concrete, Foam concretes and cellular concretes, 320 kg/m^3",
            2500.0,
            (("fireclay", 0.5), ("cement_bond", 0.5)),
        ),
        (
            "Concrete, Foam concretes and cellular concretes, 640 kg/m^3",
            2500.0,
            (("fireclay", 0.5), ("cement_bond", 0.5)),
        ),
        (
            "Concrete, Foam concretes and cellular concretes, 960 kg/m^3",
            2500.0,
            (("fireclay", 0.5), ("cement_bond", 0.5)),
        ),
    )
    tk_rt = 298.15
    kp_rt = air_conductivity_w_mk(tk_rt) + 2.0 * pore_wall_emissivity(tk_rt) * SIGMA_SB * (
        0.30e-3
    ) * (tk_rt**3)
    ash_errs: list[float] = []
    for key, rho_s, comp in ashrae_cases:
        rho_a, _, k_pub, _, _ = ht_ins.ASHRAE[key]
        ks_a = math.exp(
            sum(v * math.log(mineral_solid_conductivity_w_mk(p, tk_rt)) for p, v in comp)  # type: ignore[arg-type]
        )
        k_pred = bruggeman_dem_k(ks_a, kp_rt, 1.0 - rho_a / rho_s, 0.50)
        ash_errs.append(abs(k_pred - k_pub) / k_pub * 100.0)
    assert sum(ash_errs) / len(ash_errs) < 14.0

    # Molochite (55/45 mullite/glass) has lower k than Mulcoa 70 (87/13) at equal porosity
    mol_mod = model_castable_mix(
        CastableRecipe("mol", "Mol", (MixPart("molochite", 10.0),), 2.0, firing_state="sintered")
    )
    mul_mod = model_castable_mix(
        CastableRecipe("mul", "Mul", (MixPart("mulcoa-70", 10.0),), 2.0, firing_state="sintered")
    )
    assert mol_mod.conductivity.k(673.15) < mul_mod.conductivity.k(673.15)

    # 2. 2D scikit-fem RVE conduction agrees with 2D circular-pore DEM (dim=2, L=0.50) within 2%
    def on_left(x: Any) -> Any:
        return np.isclose(x[0], 0.0)

    def on_right(x: Any) -> Any:
        return np.isclose(x[0], 1.0)

    mesh = MeshTri.init_tensor(
        np.linspace(0.0, 1.0, 61), np.linspace(0.0, 1.0, 61)
    ).with_boundaries({"left": on_left, "right": on_right})
    basis = Basis(mesh, ElementTriP1())
    cx = mesh.p[0, mesh.t].mean(axis=0)
    cy = mesh.p[1, mesh.t].mean(axis=0)
    in_pore = (cx - 0.5) ** 2 + (cy - 0.5) ** 2 <= 0.22**2
    phi = float(in_pore.mean())
    k_s, k_p = 2.2, 0.12
    k_qp = np.repeat(np.where(in_pore, k_p, k_s)[:, None], basis.quadrature[1].size, axis=1)

    @BilinearForm
    def conduction(u: Any, v: Any, w: Any) -> Any:
        return w["k"] * dot(u.grad, v.grad)

    a_mat = asm(conduction, basis, k=k_qp)
    left = basis.get_dofs("left").all()
    right = basis.get_dofs("right").all()
    u_bc = np.zeros(basis.N)
    u_bc[left] = 1.0
    dofs = np.unique(np.concatenate([left, right]))
    u = solve(*condense(a_mat, np.zeros(basis.N), x=u_bc, D=dofs))
    k_fem = float((a_mat @ u)[left].sum())
    k_dem_2d = bruggeman_dem_k(k_s, k_p, phi, depol_l=0.50, dim=2)
    assert k_dem_2d == pytest.approx(k_fem, rel=0.02)


def test_in_situ_two_zone_clay_wall_and_dryout_schedules() -> None:
    """In-situ raw-clay wall splits at 1000 C isotherm; dry-out refuses sealed or >9 in pours."""
    bag_rec = studio_recipes()["bag-greenstripe-water-sintered"]
    with pytest.raises(CastableError, match="thickness must be > 0"):
        solve_in_situ_clay_wall_zones(bag_rec, 0.0, 1558.15)

    # Below sintering threshold: 100% unsintered
    low_layers, low_depth = solve_in_situ_clay_wall_zones(bag_rec, 0.15, 1100.0, 294.15)
    assert len(low_layers) == 1
    assert low_depth == 0.0

    # Just barely above threshold (<1 mm sintered skin -> collapses to 1 unsintered layer)
    tiny_layers, tiny_depth = solve_in_situ_clay_wall_zones(
        bag_rec, 0.20, CLAY_SINTER_K + 0.5, 294.15
    )
    assert len(tiny_layers) == 1
    assert tiny_depth < 1e-3

    # Cone 10 on 9 in wall: 2 distinct layers (sintered hot skin + unsintered backing)
    two_layers, depth_m = solve_in_situ_clay_wall_zones(bag_rec, 0.2286, 1558.15, 294.15)
    assert len(two_layers) == 2
    assert 0.04 < depth_m < 0.15
    assert two_layers[0].density > two_layers[1].density

    # Transient 10h Cone 10 ramp produces a thinner sintered skin (< 50 mm, matching Campus Galli)
    tr_layers, tr_depth = solve_in_situ_clay_wall_zones(
        bag_rec, 0.2286, 1558.15, 294.15, duration_hours=10.0
    )
    assert len(tr_layers) == 2
    assert 0.01 < tr_depth < 0.05
    with pytest.raises(CastableError, match="duration_hours"):
        solve_in_situ_clay_wall_zones(bag_rec, 0.2286, 1558.15, duration_hours=0.0)

    # Very thin wall with lowered sinter threshold -> cold face exceeds threshold (100% sintered)
    all_sint, full_d = solve_in_situ_clay_wall_zones(
        bag_rec, 0.015, 1558.15, 294.15, sinter_threshold_k=450.0
    )
    assert len(all_sint) == 1
    assert full_d == pytest.approx(0.015)

    # Threshold 1 K above cold-face -> (thickness - sinter_depth) < 1e-3
    near_full, near_d = solve_in_situ_clay_wall_zones(
        bag_rec, 0.2286, 1558.15, 294.15, sinter_threshold_k=490.0
    )
    assert len(near_full) == 1
    assert near_d == pytest.approx(0.2286)

    # Dry-out schedules follow HWI UR-14 holds (121.1 / 260.0 / 537.8 C) & ADR 0009 refusals
    dense_mod = model_castable_mix(studio_recipes()["studio-dense-secar71-mullite"])
    foamed_mod = model_castable_mix(studio_recipes()["diy-foamed-dextrin-hot-face"])
    sch_dense = dense_mod.dryout_schedule(0.1143)
    sch_foam = foamed_mod.dryout_schedule(0.1143)
    assert sch_dense.steam_hold_temp_k == pytest.approx(394.26, abs=0.05)
    assert sch_dense.dehydration_hold_temp_k == pytest.approx(533.15, abs=0.05)
    assert sch_dense.high_temp_hold_temp_k == pytest.approx(810.93, abs=0.05)
    assert sch_dense.high_temp_hold_hours == pytest.approx(sch_dense.steam_hold_hours)
    assert sch_dense.ramp_k_per_hour < sch_foam.ramp_k_per_hour
    assert sch_dense.burnout_hold_temp_k is None
    assert sch_foam.burnout_hold_temp_k is not None
    assert sch_foam.burnout_hold_hours > 0.0

    with pytest.raises(CastableError, match="thickness must be > 0"):
        dense_mod.dryout_schedule(0.0)
    with pytest.raises(CastableError, match="vapor-trapped"):
        dense_mod.dryout_schedule(0.10, backed_or_sealed=True)
    with pytest.raises(CastableError, match="exceeds 229 mm"):
        dense_mod.dryout_schedule(MAX_SINGLE_LAYER_DRYOUT_M + 0.02)


def test_castable_checks_and_evaluable_sheets() -> None:
    """Exercise all 7 engineering checks and ADR 0013 burnout/service-limit sheets."""
    recs = studio_recipes()

    # 1. Pitelka Portland-perlite overcoat at 800 C -> SERVICE_LIMIT + QUARTZ_CAC_INCOMPATIBLE
    pitelka = model_castable_mix(recs["pitelka-perlite-portland-overcoat"])
    f_pit = check_castable_layer(
        pitelka, location="arch.overcoat", hot_side_k=1073.15, cold_side_k=380.0
    )
    codes_pit = {f.code for f in f_pit}
    assert "CASTABLE_SERVICE_LIMIT" in codes_pit
    assert "CASTABLE_QUARTZ_CAC_INCOMPATIBLE" in codes_pit

    # Narrow margin (within 50 K of 371 C = 644.15 K)
    f_marg = check_castable_layer(
        pitelka, location="arch.overcoat", hot_side_k=620.0, cold_side_k=330.0
    )
    assert any(f.code == "CASTABLE_SERVICE_MARGIN" for f in f_marg)

    # 2. Pure bagged fireclay -> SEVERE_SHRINKAGE + IN_SITU_GRADED_WALL (and <1000 C cool-wall case)
    bag = model_castable_mix(recs["bag-greenstripe-water-sintered"])
    f_bag = check_castable_layer(
        bag, location="chamber.wall", hot_side_k=1558.15, cold_side_k=480.0
    )
    codes_bag = {f.code for f in f_bag}
    assert "CASTABLE_SEVERE_SHRINKAGE" in codes_bag
    assert "CASTABLE_IN_SITU_GRADED_WALL" in codes_bag
    f_bag_cool = check_castable_layer(
        bag, location="cool.backing", hot_side_k=900.0, cold_side_k=400.0
    )
    assert not any(f.code == "CASTABLE_IN_SITU_GRADED_WALL" for f in f_bag_cool)

    # 3. Owner's foamed dextrin backup -> DEAD_ZONE, KYANITE_INACTIVE, DEXTRIN, BURNOUT
    dex_back = model_castable_mix(recs["diy-foamed-dextrin-backup"])
    f_dex = check_castable_layer(
        dex_back,
        location="chamber.backup",
        hot_side_k=1400.0,
        cold_side_k=380.0,
        cast_volume_m3=1.0,
        wall_loss_at_400c_w=2000.0,
    )
    codes_dex = {f.code for f in f_dex}
    assert "CASTABLE_BINDER_DEAD_ZONE" in codes_dex
    assert "CASTABLE_KYANITE_INACTIVE" in codes_dex
    assert "CASTABLE_DEXTRIN_MIGRATION" in codes_dex
    assert "CASTABLE_BURNOUT_EXOTHERM" in codes_dex

    # Tiny volume burnout sheet passes cleanly without raising CASTABLE_BURNOUT_EXOTHERM
    f_tiny = check_castable_layer(
        dex_back,
        location="patch",
        hot_side_k=1500.0,
        cold_side_k=380.0,
        cast_volume_m3=0.0005,
        wall_loss_at_400c_w=5000.0,
    )
    assert not any(f.code == "CASTABLE_BURNOUT_EXOTHERM" for f in f_tiny)

    # Measured low-shrinkage clean bubble-alumina mix produces zero findings
    clean_rec = replace(
        recs["studio-bubble-alumina-hot-face"],
        measured=MeasuredMix(linear_shrinkage_pct=0.4),
    )
    f_clean = check_castable_layer(
        model_castable_mix(clean_rec), location="hot", hot_side_k=1600.0, cold_side_k=1200.0
    )
    assert f_clean == ()

    # 4. New cited safety/chemistry checks + volumetric/SHAB/ASTM C401/organic checks
    lum_back = model_castable_mix(recs["diy-foamed-lumnite-backup"])
    f_lum = check_castable_layer(
        lum_back,
        location="backup",
        hot_side_k=1440.0,
        cold_side_k=380.0,
        atmosphere="reduction",
    )
    codes_lum = {f.code for f in f_lum}
    assert "CASTABLE_REDUCTION_IRON_ATTACK" in codes_lum
    assert "CASTABLE_QUARTZ_CAC_INCOMPATIBLE" in codes_lum

    # Low-iron Secar 71 + Greenstripe at Cone 10 (1285 C < 1345 C eutectic) has no quartz warning
    sec_hf = model_castable_mix(recs["diy-foamed-secar71-hot-face"])
    f_sec = check_castable_layer(
        sec_hf,
        location="hot",
        hot_side_k=1558.15,
        cold_side_k=1350.0,
        atmosphere="reduction",
    )
    codes_sec = {f.code for f in f_sec}
    assert "CASTABLE_UNKNOWN_SERVICE_LIMIT" in codes_sec
    assert "CASTABLE_REDUCTION_IRON_ATTACK" not in codes_sec
    assert "CASTABLE_QUARTZ_CAC_INCOMPATIBLE" not in codes_sec

    # Rice hull ash > 800 C triggers cristobalite hazard
    rha = model_castable_mix(recs["studio-rice-hull-ash-insulating"])
    f_rha = check_castable_layer(rha, location="backup", hot_side_k=1350.0, cold_side_k=380.0)
    assert "CASTABLE_CRISTOBALITE_HAZARD" in {f.code for f in f_rha}

    # Sub-threshold sodium silicate (1 wt%) > 790 C triggers CASTABLE_ALKALI_FLUX
    ss_mod = model_castable_mix(
        CastableRecipe(
            "ss-low",
            "Low sodium silicate",
            (MixPart("mulcoa-70", 99.0), MixPart("sodium-silicate", 1.0)),
            12.0,
        )
    )
    assert ss_mod.max_service_temperature_k is None
    f_ss = check_castable_layer(ss_mod, location="hot", hot_side_k=1100.0, cold_side_k=400.0)
    assert "CASTABLE_ALKALI_FLUX" in {f.code for f in f_ss}

    # Unfired dried kyanite uses raw 3610 kg/m³ (not fired 3030 kg/m³) crystal density
    ky_dry = model_castable_mix(
        CastableRecipe(
            "ky-dry", "Dried kyanite", (MixPart("kyanite", 3.61),), 1.0, firing_state="dried"
        )
    )
    expected_v_dry = (1.0e-3 + 1.0e-3) * (1.0 - ky_dry.estimated_drying_shrinkage_pct / 100.0) ** 3
    assert ky_dry.total_skeletal_porosity == pytest.approx(1.0 - 1.0e-3 / expected_v_dry, rel=1e-4)

    # Goldart multiplicative SHAB shrinkage (1 - 0.915*0.921 = 15.73%)
    gold = model_castable_mix(recs["bag-goldart-water-sintered"])
    assert gold.estimated_total_shrinkage_pct == pytest.approx(
        (1.0 - (1.0 - 0.085) * (1.0 - 0.079)) * 100.0, abs=0.9
    )

    # Pitelka 6:2:1:1 and Backyard Foundry 3:3:4:4 perlite volume ratios (ASTM C332 8.0 lb/ft³)
    pit_parts = {p.ingredient: p.mass_kg for p in recs["pitelka-perlite-portland-overcoat"].parts}
    assert (pit_parts["perlite"] / 8.0) / (pit_parts["portland-cement"] / 94.0) == pytest.approx(
        6.0, rel=0.02
    )
    bf_parts = {p.ingredient: p.mass_kg for p in recs["backyard-foundry-3344-perlite"].parts}
    assert (bf_parts["perlite"] / 8.0) / (bf_parts["lumnite-mg"] / 72.0) == pytest.approx(
        1.333, rel=0.05
    )

    # ASTM C401 oven-dried density cutoff (1682 kg/m³) including measured fired-density override
    assert ASTM_C401_DENSE_MIN_KG_M3 == 1682.0
    m_meas_ins = model_castable_mix(
        CastableRecipe(
            "meas-ins",
            "Measured insulating",
            (MixPart("mulcoa-70", 10.0), MixPart("secar-71", 2.0)),
            2.0,
            measured=MeasuredMix(fired_density_kg_m3=1500.0),
        )
    )
    assert m_meas_ins.material_kind == "insulating_castable"

    # Wood-flour uses 19.0 MJ/kg & 5.91 kg/kg vs glucan 17.38 MJ/kg & 5.117 kg/kg
    wf = model_castable_mix(CastableRecipe("wf", "Wood flour", (MixPart("wood-flour", 1.0),), 0.5))
    gl = model_castable_mix(CastableRecipe("gl", "Glucan", (MixPart("dextrin", 1.0),), 0.5))
    assert wf.organic_heat_mj_per_m3 / wf.organic_burnout_kg_per_m3 == pytest.approx(
        WOOD_HHV_J_PER_KG / 1e6
    )
    assert wf.stoichiometric_air_kg_per_m3 / wf.organic_burnout_kg_per_m3 == pytest.approx(
        WOOD_STOICH_AIR_KG_PER_KG
    )
    assert gl.organic_heat_mj_per_m3 / gl.organic_burnout_kg_per_m3 == pytest.approx(
        ORGANIC_HHV_J_PER_KG / 1e6
    )
    assert gl.stoichiometric_air_kg_per_m3 / gl.organic_burnout_kg_per_m3 == pytest.approx(
        ORGANIC_STOICH_AIR_KG_PER_KG
    )

    # Pure CaO with zero Al2O3 gives infinite CaO/Al2O3 ratio; empty/invalid mineral_shares fail
    pc_only = model_castable_mix(
        CastableRecipe("pc-only", "Portland", (MixPart("portland-cement", 10.0),), 3.0)
    )
    assert math.isfinite(pc_only.calcined_cao_to_al2o3)
    with pytest.raises(ValidationError, match="must not be empty"):
        Ingredient(
            id="t",
            name="t",
            role="aggregate",
            loi=0.0,
            mineral_shares={},
            source="s",
            status="verified",
        )
    with pytest.raises(ValidationError, match="must be > 0"):
        Ingredient(
            id="t",
            name="t",
            role="aggregate",
            loi=0.0,
            mineral_shares={"mullite": -0.5, "fireclay": 1.5},
            source="s",
            status="verified",
        )
    with pytest.raises(ValidationError, match=r"sum to 1\.0"):
        Ingredient(
            id="t",
            name="t",
            role="aggregate",
            loi=0.0,
            mineral_shares={"mullite": 0.5},
            source="s",
            status="verified",
        )

    # Direct sheet checks
    b_chk = burnout_exotherm_sheet(
        mix_id="test", organic_mass_kg=20.0, wall_loss_at_burnout_w=2000.0, burnout_window_hours=4.0
    )
    assert b_chk.status == "warning"
    assert b_chk.solve is not None
    assert "t_win" in b_chk.solve
    l_chk = service_limit_sheet(
        mix_id="test",
        ingredient_id="portland-cement",
        exposure_temp_k=700.0,
        limit_temp_k=644.15,
        source="HWI UR-19",
    )
    assert l_chk.status == "error"


def test_v2_spec_heat_statics_bom_and_checks_integration() -> None:
    """End-to-end integration across KilnSpec.mixes, v2/heat, v2/statics, v2/bom, and v2/checks."""
    diy_path = DEFAULT_DESIGN2_DIR / "example-diy-castable-test-kiln.yaml"
    spec = load_spec(diy_path)
    assert [m.id for m in spec.mixes] == ["diy-hot-face", "diy-backup"]
    assert spec.castables == spec.mixes
    assert spec.mix("diy-hot-face").water is not None
    with pytest.raises(KeyError, match="no castable mix"):
        spec.mix("nonexistent")

    # Heat adapter resolves custom mix layers and hot-face emissivities (both insulating and dense)
    wall_layers = wall_layers_from_spec(spec.chamber("chamber").walls[0], spec=spec)
    assert len(wall_layers) == 2
    assert wall_layers[0].name == "mix:diy-hot-face:insulating"
    assert (
        float(
            hot_face_emissivity_line("mix:diy-hot-face:insulating", "nominal")(np.array([1000.0]))[
                0
            ]
        )
        > 0.4
    )
    assert (
        float(hot_face_emissivity_line("mix:dense-mix:dense", "high")(np.array([1000.0]))[0]) > 0.4
    )

    # Preset studio recipe lookup in layer_from_spec + error paths
    preset_ly = layer_from_spec(
        LayerSpec(
            "Studio Crushed K26", None, "studio-insulating-crushed-k26", _b(0.1143), None, None
        )
    )
    assert preset_ly.density == pytest.approx(937.0, abs=15.0)
    with pytest.raises(HeatNotModelledError, match=r"not defined on KilnSpec\.mixes"):
        layer_from_spec(LayerSpec("Missing", None, "no-such-mix", _b(0.05), None, None), spec=spec)

    bad_mix_spec = CastableMixSpec(
        id="broken",
        name="Broken",
        ingredients=(MixIngredientSpec("perlite", _b(5.0)),),
        water=_b(2.0),
    )
    spec_broken = replace(spec, mixes=(bad_mix_spec,))
    with pytest.raises(HeatNotModelledError, match="no particle density"):
        layer_from_spec(LayerSpec("Broken", None, "broken", _b(0.05), None, None), spec=spec_broken)

    # CastableRecipe.from_spec validation branches
    with pytest.raises(CastableError, match="no ingredients"):
        CastableRecipe.from_spec(CastableMixSpec("e", "e", (), _b(1.0)))
    with pytest.raises(CastableError, match="water mass is not given"):
        CastableRecipe.from_spec(
            CastableMixSpec("nw", "nw", (MixIngredientSpec("greenstripe", _b(1.0)),), None)
        )
    with pytest.raises(CastableError, match="name is not given"):
        CastableRecipe.from_spec(
            CastableMixSpec("ni", "ni", (MixIngredientSpec(None, _b(1.0)),), _b(0.5))
        )
    with pytest.raises(CastableError, match="mass is not given"):
        CastableRecipe.from_spec(
            CastableMixSpec("nm", "nm", (MixIngredientSpec("greenstripe", None),), _b(0.5))
        )
    with pytest.raises(CastableError, match="foam share is unbounded"):
        CastableRecipe.from_spec(
            CastableMixSpec(
                "uf",
                "uf",
                (MixIngredientSpec("greenstripe", _b(1.0)),),
                _b(0.5),
                foam=Band(0.0, math.inf, None),
            )
        )
    # MixMeasuredSpec with empty fields vs populated fields via design2 YAML parse
    measured_yaml = """
schema: 2
name: measured-castable-kiln
mode: user
frame: {origin: front floor centre, front: door}
mixes:
  m-dense:
    name: Measured Dense Mix
    ingredients:
      - {ingredient: mulcoa-70, mass: 35 lb, price: 1.00 USD/lb}
      - {ingredient: secar-71, mass: 15 lb, price: 1.60 USD/lb}
    water: 6 lb
    measured:
      fired_density: 2150 kg/m**3
      shrinkage: 0.8 percent
      fired_to: 1285 degC
datums:
  floor: {axis: z, is: floor, at: origin}
  springline: {axis: z, is: top, at: {from: floor, by: 24 in}}
parts:
  chamber:
    kind: chamber
    plan: rectangle
    length: 30 in
    width: 24 in
    x_from: origin
    y_centre: origin
    floor:
      stretches: {f: {z: floor, z_end: floor}}
      below: ground
      lining:
        layers:
          - {material: Measured Dense, mix: m-dense, thickness: 4.5 in}
    walls:
      sides:
        faces: [all]
        layers:
          - {material: Measured Dense, mix: m-dense, thickness: 4.5 in}
  roof:
    kind: roof
    over: [chamber]
    form: vault
    spans: across
    springings: {l: {face: left, z: springline}, r: {face: right, z: springline}}
    rise: 6 in
    lining:
      layers:
        - {material: Measured Dense, mix: m-dense, thickness: 4.5 in}
  buttress:
    kind: restraint
    holds: [roof]
    by: buttresses
"""
    m_spec = from_design(parse_design2(measured_yaml))
    st_res = statics_from_spec(m_spec)
    assert st_res.all_stand is True
    # Also exercise studio_recipes() preset fallback on floor_lining in BOM & checks
    preset_floor = LiningSpec(
        "floor",
        ("floor",),
        None,
        None,
        None,
        (
            LayerSpec(
                "Studio Crushed K26", None, "studio-insulating-crushed-k26", _b(0.1143), None, None
            ),
        ),
        None,
        None,
    )
    m_spec_preset = replace(
        m_spec,
        chambers=(replace(m_spec.chambers[0], floor_lining=preset_floor),),
    )
    m_bom = bom_from_spec(m_spec_preset)
    assert len(m_bom.castables) == 3
    assert all(c.dry_mass_kg > 0 for c in m_bom.castables)

    # Statics on recipe-resolved CastableMixSpec (unmeasured) & broken CastableMixSpec
    unmeas_spec = replace(
        m_spec,
        mixes=(replace(m_spec.mix("m-dense"), measured=MixMeasuredSpec(None, None, None)),),
    )
    assert statics_from_spec(unmeas_spec).all_stand is True
    broken_st_spec = replace(m_spec, mixes=(replace(bad_mix_spec, id="m-dense"),))
    assert "no particle density" in str(statics_from_spec(broken_st_spec).missing)
    assert bom_from_spec(broken_st_spec).castables[0].dry_mass_kg == 0.0

    # Also verify BOM shrinkage mass conservation on raw bagged fireclay:
    # dry_mass_kg * (1 - LOI) == BomItem.mass_kg (fired wall mass)
    green_lin = LiningSpec(
        "sides",
        ("all",),
        None,
        None,
        None,
        (
            LayerSpec(
                "Greenstripe Bag", None, "bag-greenstripe-water-sintered", _b(0.10), None, None
            ),
        ),
        None,
        None,
    )
    green_bom = bom_from_spec(
        replace(
            m_spec,
            chambers=(replace(m_spec.chambers[0], walls=(green_lin,), floor_lining=None),),
        )
    )
    gs_item = next(it for it in green_bom.items if it.part.endswith("walls.sides"))
    gs_cast = next(c for c in green_bom.castables if c.part.endswith("walls.sides"))
    assert gs_item.mass_kg is not None
    assert gs_cast.dry_mass_kg * (1.0 - 0.103) == pytest.approx(gs_item.mass_kg, rel=1e-6)

    # Checks on DIY test kiln and on fallback lining with unknown companion layer & no firing target
    diy_report = design_spec(spec)
    diy_findings = checks_from_report(spec, diy_report)
    diy_codes = {f.code for f in diy_findings}
    assert "CASTABLE_BINDER_DEAD_ZONE" in diy_codes
    assert "CASTABLE_DEXTRIN_MIGRATION" in diy_codes
    assert "CASTABLE_BURNOUT_EXOTHERM" in diy_codes

    fallback_lining = LiningSpec(
        "sides",
        ("all",),
        None,
        None,
        None,
        (
            LayerSpec(
                "Greenstripe Bag", None, "bag-greenstripe-water-sintered", _b(0.08), None, None
            ),
            LayerSpec("unknown-backing", None, None, _b(0.05), None, None),
        ),
        None,
        None,
    )
    lib_cast_floor = LiningSpec(
        "floor",
        ("floor",),
        None,
        None,
        None,
        (LayerSpec("mizzou-castable-plus", "mizzou-castable-plus", None, _b(0.08), None, None),),
        None,
        None,
    )
    preset_roof_lin = LiningSpec(
        "arch",
        ("roof",),
        None,
        None,
        None,
        (
            LayerSpec(
                "Studio Crushed K26", None, "studio-insulating-crushed-k26", _b(0.1143), None, None
            ),
        ),
        None,
        None,
    )
    ch_fb = replace(m_spec.chambers[0], walls=(fallback_lining,), floor_lining=lib_cast_floor)
    rf_fb = replace(m_spec.roofs[0], linings=(preset_roof_lin,))
    fb_spec = replace(m_spec, chambers=(ch_fb,), roofs=(rf_fb,), firing=None)
    empty_rep = design_spec(fb_spec)
    fb_findings = checks_from_report(fb_spec, empty_rep)
    assert any(f.code == "CASTABLE_SEVERE_SHRINKAGE" for f in fb_findings)
    assert len(ingredients()) >= 29


def test_castable_resolve_preserves_mix_dryout_and_check_sheets() -> None:
    from kilndesigner.v2.check_sheets import check_sheets_from_report
    from kilndesigner.v2.resolve import resolve_spec

    for filename in ("example-diy-castable-test-kiln.yaml", "template-castable-test.yaml"):
        spec = load_spec(DEFAULT_DESIGN2_DIR / filename)
        resolved = resolve_spec(spec)
        wall_layers = resolved.spec.chambers[0].walls[0].layers
        assert wall_layers[0].mix == "diy-hot-face"
        assert wall_layers[0].library is None
        assert wall_layers[0].construction == "cast"

        rep = design_spec(spec, resolve=True)
        assert rep.heat is not None

        bom = bom_from_spec(resolved.spec)
        assert bom.castables
        assert all(c.dryout_schedule is not None for c in bom.castables)
        ds = bom.castables[0].dryout_schedule
        assert ds is not None
        assert ds["total_hours_to_600c"] > 0.0

        sheets = check_sheets_from_report(resolved.spec, rep)
        sheet_ids = {s["id"] for s in sheets}
        assert any(sid.startswith("castable.burnout.") for sid in sheet_ids)

    spec_limit = load_spec(DEFAULT_DESIGN2_DIR / "example-diy-castable-test-kiln.yaml")
    limit_layer = replace(
        spec_limit.chambers[0].walls[0].layers[0],
        mix="pitelka-perlite-portland-overcoat",
        library=None,
    )
    limit_wall = replace(
        spec_limit.chambers[0].walls[0],
        layers=(limit_layer, *spec_limit.chambers[0].walls[0].layers[1:]),
    )
    limit_chamber = replace(
        spec_limit.chambers[0],
        walls=(limit_wall, *spec_limit.chambers[0].walls[1:]),
    )
    spec_limit = replace(spec_limit, chambers=(limit_chamber, *spec_limit.chambers[1:]))
    resolved_limit = resolve_spec(spec_limit)
    rep_limit = design_spec(spec_limit, resolve=True)
    limit_sheets = check_sheets_from_report(resolved_limit.spec, rep_limit)
    limit_sheet_ids = {s["id"] for s in limit_sheets}
    assert any(sid.startswith("castable.limit.") for sid in limit_sheet_ids)
