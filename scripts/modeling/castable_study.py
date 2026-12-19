"""Comparative home & studio castable modeling study and 2D scikit-fem RVE verification.

Models the full progression from bagged fireclay + water (dried, unsintered, sintered, and
2-zone in-situ fired walls) through vernacular clay-sand/clay-grog/burnout/paperclay recipes,
surfactant-foamed dextrin vs hydraulic-set mixes, and CAC/perlite/vermiculite/crushed-IFB/
bubble-alumina castables, plus transient 10-hour Cone 10 wall energy balances and end-to-end
Engine v2 checks on ``examples/design2/example-diy-castable-test-kiln.yaml``.

Usage::

    C:/Users/bellows/.local/bin/uv.exe run python scripts/modeling/castable_study.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from skfem import Basis, BilinearForm, ElementTriP1, MeshTri, asm, condense, solve
from skfem.helpers import dot

from kilndesigner.library import material
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer, TransientWall
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.bom import bom_from_spec
from kilndesigner.v2.castables import (
    CastableModel,
    CastableRecipe,
    bruggeman_dem_k,
    check_castable_layer,
    model_castable_mix,
    solve_in_situ_clay_wall_zones,
    studio_recipes,
)
from kilndesigner.v2.checks import checks_from_report
from kilndesigner.v2.heat.from_spec import wall_layers_from_spec
from kilndesigner.v2.report import design_spec
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, load_spec
from kilndesigner.v2.statics.from_spec import statics_from_spec

ROOT = Path(__file__).resolve().parents[2]
CONE_10_K = 1558.15  # 1285 °C (Orton Cone 10 at 60 °C/h)
AMBIENT_K = 294.15  # 21 °C
CHAMBER_WALL_AREA_M2 = 10.0  # reference 10 m² studio kiln envelope for wall comparisons


def _commercial_layer(mat_id: str, thickness_m: float) -> Layer:
    m = material(mat_id)
    rho = float(si(parse_quantity(m.density), "kg/m**3"))
    if m.specific_heat is not None:
        ts, cs = m.specific_heat.to_points()
    else:
        fb = material("firebrick-high-duty-jet-dp").specific_heat
        assert fb is not None
        ts, cs = fb.to_points()
    return Layer(m.id, thickness_m, m.k, rho, HeatCapacity(tuple(ts), tuple(cs)))


def run_stage1_bagged_fireclay_study() -> list[dict[str, Any]]:
    """Stage 1: 50 lb bag of fireclay/kaolin + water across clays, states, and 2-zone walls."""
    print("=" * 98)
    print("STAGE 1: BAGGED FIRECLAY / KAOLIN + WATER (50 LB BAG + 25 WT% WATER)")
    print("=" * 98)
    hdr = (
        f"{'Clay':15s} {'State':10s} {'Wet':>6s} {'Quart':>6s} {'Shrink':>6s} "
        f"{'Rho':>6s} {'Phi':>5s} {'k(25C)':>7s} {'k(600C)':>7s} {'k(1100C)':>8s}"
    )
    print(hdr)
    print("-" * len(hdr))

    rows: list[dict[str, Any]] = []
    for clay_id in ("greenstripe", "hawthorn-bond", "lincoln-60", "epk-kaolin", "goldart"):
        w_share = 0.28 if clay_id == "epk-kaolin" else 0.25
        for state in ("dried", "unsintered", "sintered"):
            rec = CastableRecipe.bagged_fireclay_and_water(
                clay_id, water_fraction_of_dry=w_share, firing_state=state
            )
            mod = model_castable_mix(rec)
            k25 = mod.conductivity.k(298.15)
            k600 = mod.conductivity.k(873.15)
            k1100 = mod.conductivity.k(1373.15)
            quart_lb = mod.wet_quart_weight_kg * 2.20462262
            print(
                f"{clay_id:15s} {state:10s} {mod.wet_density_kg_m3:6.0f} "
                f"{quart_lb:5.2f}lb {mod.applied_linear_shrinkage_pct:5.1f}% "
                f"{mod.fired_density_kg_m3:6.0f} {mod.total_skeletal_porosity * 100:4.1f}% "
                f"{k25:7.3f} {k600:7.3f} {k1100:8.3f}"
            )
            rows.append(
                {
                    "clay": clay_id,
                    "state": state,
                    "wet_density_kg_m3": round(mod.wet_density_kg_m3, 1),
                    "applied_shrinkage_pct": round(mod.applied_linear_shrinkage_pct, 2),
                    "density_kg_m3": round(mod.fired_density_kg_m3, 1),
                    "porosity_pct": round(mod.total_skeletal_porosity * 100.0, 1),
                    "k_25c": round(k25, 3),
                    "k_600c": round(k600, 3),
                    "k_1100c": round(k1100, 3),
                }
            )

    print("\n--- In-Situ 2-Zone Firing of a 9 in (228.6 mm) Raw Clay Wall at Cone 10 (1285 °C) ---")
    surf = StillAirSurface("vertical", 1.0, 0.90)
    for label, rec in (
        ("Pure Greenstripe + 25% water", studio_recipes()["bag-greenstripe-water-sintered"]),
        ("Hotchkiss 50/50 Lincoln 60 + sand", studio_recipes()["hotchkiss-50-50-clay-sand"]),
    ):
        zones_tr, d_tr = solve_in_situ_clay_wall_zones(
            rec, 0.2286, CONE_10_K, AMBIENT_K, duration_hours=10.0
        )
        zones, s_depth = solve_in_situ_clay_wall_zones(rec, 0.2286, CONE_10_K, AMBIENT_K)
        slabs = [Slab(ly.name, ly.thickness, ly.conductivity) for ly in zones]
        sol_graded = solve_wall(slabs, CONE_10_K, AMBIENT_K, surf)
        through_layer = model_castable_mix(rec).to_layer(0.2286)
        sol_through = solve_wall(
            [Slab(through_layer.name, 0.2286, through_layer.conductivity)],
            CONE_10_K,
            AMBIENT_K,
            surf,
        )
        shell_c = sol_graded.surface - 273.15
        print(
            f"  {label:36s}: 10h transient = {d_tr * 1000:4.1f} mm ({len(zones_tr)}z) | "
            f"steady bound = {s_depth * 1000:5.1f} mm / 228.6 mm | "
            f"graded flux = {sol_graded.heat_flow:6.0f} W/m² (shell {shell_c:5.1f} °C) vs "
            f"through-sintered = {sol_through.heat_flow:6.0f} W/m²"
        )
    return rows


def run_stage2_recipe_catalog() -> list[dict[str, Any]]:
    """Stage 2: Compare all 20 cited studio recipes across density, porosity, k(T), and dry-out."""
    print("\n" + "=" * 98)
    print("STAGE 2: FULL STUDIO & VERNACULAR CASTABLE CATALOG (280 - 2300+ KG/M³)")
    print("=" * 98)
    hdr = (
        f"{'Recipe ID':34s} {'Rho':>5s} {'Phi':>5s} {'Shrk':>5s} "
        f"{'k400':>6s} {'k800':>6s} {'k1100':>6s} {'Limit':>6s} {'OrgMJ':>6s}"
    )
    print(hdr)
    print("-" * len(hdr))

    out: list[dict[str, Any]] = []
    for rid, rec in studio_recipes().items():
        mod = model_castable_mix(rec)
        k400 = mod.conductivity.k(673.15)
        k800 = mod.conductivity.k(1073.15)
        k1100 = mod.conductivity.k(1373.15)
        lim_str = (
            f"{mod.max_service_temperature_k - 273.15:5.0f}C"
            if mod.max_service_temperature_k is not None
            else "unknown"
        )
        print(
            f"{rid:34s} {mod.fired_density_kg_m3:5.0f} {mod.total_skeletal_porosity * 100:4.0f}% "
            f"{mod.estimated_total_shrinkage_pct:4.1f}% {k400:6.3f} {k800:6.3f} {k1100:6.3f} "
            f"{lim_str:>6s} {mod.organic_heat_mj_per_m3:6.0f}"
        )
        out.append(
            {
                "id": rid,
                "fired_density_kg_m3": round(mod.fired_density_kg_m3, 1),
                "porosity_pct": round(mod.total_skeletal_porosity * 100.0, 1),
                "est_shrinkage_pct": round(mod.estimated_total_shrinkage_pct, 2),
                "k_400c": round(k400, 3),
                "k_800c": round(k800, 3),
                "k_1100c": round(k1100, 3),
                "limit_c": (
                    round(mod.max_service_temperature_k - 273.15, 0)
                    if mod.max_service_temperature_k is not None
                    else None
                ),
                "organic_heat_mj_m3": round(mod.organic_heat_mj_per_m3, 1),
            }
        )
    return out


def _simulate_10h_cone10_firing(
    layers: tuple[Layer, ...], area_m2: float
) -> tuple[float, float, float]:
    """Run a real 10-hour transient wall ramp (21 -> 1285 °C) with 10-minute implicit steps."""
    surf = StillAirSurface("vertical", 1.2, 0.90)
    tw = TransientWall(
        layers=list(layers),
        surface=surf,
        t_ambient=AMBIENT_K,
        t_initial=AMBIENT_K,
        area=lambda _: area_m2,
    )
    n_steps = 60  # 60 x 600 s = 10 hours
    dt = 600.0
    heat_in_j = 0.0
    stored_j = 0.0
    surf_end_k = AMBIENT_K
    for step_idx in range(1, n_steps + 1):
        frac = step_idx / n_steps
        t_ch = AMBIENT_K + frac * (CONE_10_K - AMBIENT_K)
        res = tw.prepare(dt)(t_ch)
        tw.commit(t_ch, res.surface)
        heat_in_j += res.heat_in
        stored_j += res.stored
        surf_end_k = res.surface
    return heat_in_j / 1e6, stored_j / 1e6, surf_end_k - 273.15


def run_stage3_wall_assemblies() -> list[dict[str, Any]]:
    """Stage 3: Steady + 10h transient Cone 10 kiln wall simulations & engineering check audit."""
    print("\n" + "=" * 98)
    print("STAGE 3: CONE 10 KILN WALL ASSEMBLIES (10 M² ENVELOPE, STEADY + 10H TRANSIENT FIRING)")
    print("=" * 98)
    recs = studio_recipes()
    surf = StillAirSurface("vertical", 1.2, 0.90)

    graded_green, _ = solve_in_situ_clay_wall_zones(
        recs["bag-greenstripe-water-sintered"], 0.2286, CONE_10_K, AMBIENT_K
    )
    graded_hotch, _ = solve_in_situ_clay_wall_zones(
        recs["hotchkiss-50-50-clay-sand"], 0.2286, CONE_10_K, AMBIENT_K
    )

    def m_layer(rid: str, inches: float) -> tuple[Layer, CastableModel]:
        mod = model_castable_mix(recs[rid])
        return mod.to_layer(inches * 0.0254), mod

    assemblies: list[tuple[str, tuple[Layer, ...], list[tuple[str, CastableModel | None]]]] = [
        (
            "1. 9in Bagged Greenstripe+Water (2-zone)",
            graded_green,
            [("hot_zone", model_castable_mix(recs["bag-greenstripe-water-sintered"]))],
        ),
        (
            "2. 9in Hotchkiss 50/50 Clay+Sand (2-zone)",
            graded_hotch,
            [("block", model_castable_mix(recs["hotchkiss-50-50-clay-sand"]))],
        ),
        (
            "3. 4.5in Olsen 60/40 + 4.5in Sawdust IFB",
            (
                m_layer("olsen-60-40-clay-grog", 4.5)[0],
                m_layer("sawdust-burnout-clay-grog", 4.5)[0],
            ),
            [
                ("hot", m_layer("olsen-60-40-clay-grog", 4.5)[1]),
                ("back", m_layer("sawdust-burnout-clay-grog", 4.5)[1]),
            ],
        ),
        (
            "4. 2in Foamed Dextrin K26 + 9in Dextrin K16",
            (
                m_layer("diy-foamed-dextrin-hot-face", 2.0)[0],
                m_layer("diy-foamed-dextrin-backup", 9.0)[0],
            ),
            [
                ("hot", m_layer("diy-foamed-dextrin-hot-face", 2.0)[1]),
                ("back", m_layer("diy-foamed-dextrin-backup", 9.0)[1]),
            ],
        ),
        (
            "5. 2in Foamed Secar71 + 9in Foamed Lumnite",
            (
                m_layer("diy-foamed-secar71-hot-face", 2.0)[0],
                m_layer("diy-foamed-lumnite-backup", 9.0)[0],
            ),
            [
                ("hot", m_layer("diy-foamed-secar71-hot-face", 2.0)[1]),
                ("back", m_layer("diy-foamed-lumnite-backup", 9.0)[1]),
            ],
        ),
        (
            "6. 4.5in Crushed-K26 + 3in Pitelka Perlite",
            (
                m_layer("studio-insulating-crushed-k26", 4.5)[0],
                m_layer("pitelka-perlite-portland-overcoat", 3.0)[0],
            ),
            [
                ("hot", m_layer("studio-insulating-crushed-k26", 4.5)[1]),
                ("overcoat", m_layer("pitelka-perlite-portland-overcoat", 3.0)[1]),
            ],
        ),
        (
            "7. 2in Bubble-Al2O3 + 6in Rice-Hull-Ash",
            (
                m_layer("studio-bubble-alumina-hot-face", 2.0)[0],
                m_layer("studio-rice-hull-ash-insulating", 6.0)[0],
            ),
            [
                ("hot", m_layer("studio-bubble-alumina-hot-face", 2.0)[1]),
                ("back", m_layer("studio-rice-hull-ash-insulating", 6.0)[1]),
            ],
        ),
        (
            "8. Commercial: 2.5in KOL-30 + 4.5in Kaolite2300",
            (
                _commercial_layer("kast-o-lite-30-li-plus", 2.5 * 0.0254),
                _commercial_layer("kaolite-2300-li", 4.5 * 0.0254),
            ),
            [],
        ),
    ]

    hdr = (
        f"{'Wall Assembly':44s} {'SteadykW':>8s} {'ShellC':>6s} {'InterfC':>7s} "
        f"{'10hInMJ':>7s} {'LatMJ':>6s} {'StoreMJ':>7s} {'Checks'}"
    )
    print(hdr)
    print("-" * 112)

    results: list[dict[str, Any]] = []
    for title, layers, check_pairs in assemblies:
        slabs = [Slab(ly.name, ly.thickness, ly.conductivity) for ly in layers]
        steady = solve_wall(slabs, CONE_10_K, AMBIENT_K, surf)
        steady_kw = (steady.heat_flow * CHAMBER_WALL_AREA_M2) / 1000.0
        interf_c = (
            (steady.interfaces[0] - 273.15) if steady.interfaces else (steady.surface - 273.15)
        )
        in_mj, store_mj, _ = _simulate_10h_cone10_firing(layers, CHAMBER_WALL_AREA_M2)
        atm = "reduction" if title.startswith(("4.", "5.")) else None
        latent_mj = 0.0

        codes: list[str] = []
        temps = steady.temperatures
        for idx, (loc, mod) in enumerate(check_pairs):
            if mod is None:
                continue
            t_hot = temps[min(idx, len(temps) - 1)]
            t_cold = temps[min(idx + 1, len(temps) - 1)]
            vol = layers[min(idx, len(layers) - 1)].thickness * CHAMBER_WALL_AREA_M2
            latent_mj += (
                mod.first_firing_water_evap_mj_per_m3 + mod.first_firing_dehydroxylation_mj_per_m3
            ) * vol
            for f in check_castable_layer(
                mod,
                location=loc,
                hot_side_k=t_hot,
                cold_side_k=t_cold,
                cast_volume_m3=vol,
                wall_loss_at_400c_w=2500.0,
                atmosphere=atm,
            ):
                tag = f"{f.code.replace('CASTABLE_', '')}({f.severity[0].upper()})"
                if f.code != "CASTABLE_SHRINKAGE_UNMEASURED" and tag not in codes:
                    codes.append(tag)

        code_str = ", ".join(codes) if codes else "CLEAN"
        print(
            f"{title:44s} {steady_kw:8.2f} {steady.surface - 273.15:6.1f} {interf_c:7.0f} "
            f"{in_mj:7.1f} {latent_mj:6.0f} {store_mj:7.1f} {code_str}"
        )
        results.append(
            {
                "assembly": title,
                "steady_loss_kw": round(steady_kw, 2),
                "steady_shell_c": round(steady.surface - 273.15, 1),
                "interface_c": round(interf_c, 1),
                "transient_10h_input_mj": round(in_mj, 1),
                "first_firing_latent_mj": round(latent_mj, 1),
                "transient_10h_stored_mj": round(store_mj, 1),
                "flags": codes,
            }
        )
    return results


def run_stage4_skfem_3phase_rve() -> list[dict[str, Any]]:
    """Stage 4: 2D scikit-fem RVE homogenization on 3-phase aggregate+matrix+pore cell."""
    print("\n" + "=" * 98)
    print(
        "STAGE 4: 2D SCIKIT-FEM RVE HOMOGENIZATION (3-PHASE AGGREGATE + MATRIX + PORES AT 800 °C)"
    )
    print("=" * 98)

    def on_left(x: Any) -> Any:
        return np.isclose(x[0], 0.0)

    def on_right(x: Any) -> Any:
        return np.isclose(x[0], 1.0)

    mesh = MeshTri.init_tensor(
        np.linspace(0.0, 1.0, 85), np.linspace(0.0, 1.0, 85)
    ).with_boundaries({"left": on_left, "right": on_right})
    basis = Basis(mesh, ElementTriP1())
    p = mesh.p
    t = mesh.t
    cx = p[0, t].mean(axis=0)
    cy = p[1, t].mean(axis=0)

    @BilinearForm
    def conduction(u: Any, v: Any, w: Any) -> Any:
        return w["k"] * dot(u.grad, v.grad)

    # 3-phase castable RVE at 800 °C:
    # - Mullite grog inclusions (k_agg = 2.96 W/(m·K)) at 4 quadrant centers
    # - Fireclay/CAC binder matrix (k_mat = 1.85 W/(m·K))
    # - Circular pores (k_pore = 0.105 W/(m·K)) on a 3x3 lattice
    k_agg = 2.96
    k_mat = 1.85
    k_pore = 0.105
    pore_centers = (
        (0.20, 0.20),
        (0.50, 0.20),
        (0.80, 0.20),
        (0.20, 0.50),
        (0.50, 0.50),
        (0.80, 0.50),
        (0.20, 0.80),
        (0.50, 0.80),
        (0.80, 0.80),
    )
    agg_centers = ((0.35, 0.35), (0.35, 0.65), (0.65, 0.35), (0.65, 0.65))

    out: list[dict[str, Any]] = []
    for r_agg, r_pore in ((0.11, 0.06), (0.10, 0.09), (0.09, 0.12)):
        in_pore = np.zeros_like(cx, dtype=bool)
        for px, py in pore_centers:
            in_pore |= (cx - px) ** 2 + (cy - py) ** 2 <= r_pore**2
        in_agg = np.zeros_like(cx, dtype=bool)
        for ax, ay in agg_centers:
            in_agg |= ((cx - ax) ** 2 + (cy - ay) ** 2 <= r_agg**2) & (~in_pore)

        phi_pore = float(in_pore.mean())
        v_agg = float(in_agg.mean())
        v_mat = 1.0 - phi_pore - v_agg
        k_elem = np.where(in_pore, k_pore, np.where(in_agg, k_agg, k_mat))
        k_qp = np.repeat(k_elem[:, None], basis.quadrature[1].size, axis=1)

        a_mat = asm(conduction, basis, k=k_qp)
        left = basis.get_dofs("left").all()
        right = basis.get_dofs("right").all()
        u_bc = np.zeros(basis.N)
        u_bc[left] = 1.0
        u_bc[right] = 0.0
        dofs = np.unique(np.concatenate([left, right]))
        u = solve(*condense(a_mat, np.zeros(basis.N), x=u_bc, D=dofs))
        k_fem = float((a_mat @ u)[left].sum())

        # Analytical 2-step: geometric solid skeleton k_s + 2D circular-pore DEM (L_2d = 0.5)
        f_agg = v_agg / (v_agg + v_mat)
        ks_solid = float(np.exp(f_agg * np.log(k_agg) + (1.0 - f_agg) * np.log(k_mat)))
        k_dem_2d = bruggeman_dem_k(ks_solid, k_pore, phi_pore, depol_l=0.50, dim=2)
        diff_pct = (k_dem_2d - k_fem) / k_fem * 100.0
        print(
            f"  v_agg={v_agg:.3f}, v_mat={v_mat:.3f}, phi={phi_pore:.3f} | "
            f"skfem 2D RVE k_eff = {k_fem:.4f} W/(m·K) | "
            f"DEM(L=0.50) = {k_dem_2d:.4f} ({diff_pct:+5.2f}%)"
        )
        out.append(
            {
                "v_agg": round(v_agg, 4),
                "v_mat": round(v_mat, 4),
                "phi_pore": round(phi_pore, 4),
                "k_fem": round(k_fem, 4),
                "k_dem_2d": round(k_dem_2d, 4),
                "diff_pct": round(diff_pct, 2),
            }
        )
    return out


def run_stage5_diy_test_kiln_v2_integration() -> dict[str, Any]:
    """Stage 5: End-to-end Engine v2 evaluation of example-diy-castable-test-kiln.yaml."""
    print("\n" + "=" * 98)
    print("STAGE 5: ENGINE V2 END-TO-END AUDIT OF example-diy-castable-test-kiln.yaml")
    print("=" * 98)
    path = DEFAULT_DESIGN2_DIR / "example-diy-castable-test-kiln.yaml"
    spec = load_spec(path)
    wall_layers = wall_layers_from_spec(spec.chamber("chamber").walls[0], spec=spec)
    bom = bom_from_spec(spec)
    statics = statics_from_spec(spec)
    report = design_spec(spec)
    findings = checks_from_report(spec, report)

    print(f"  Kiln: {spec.name} | Resolved mixes: {[m.id for m in spec.mixes]}")
    for ly in wall_layers:
        print(
            f"  Wall layer {ly.name:30s}: t={ly.thickness * 1000:5.1f} mm, "
            f"rho={ly.density:5.0f} kg/m³, k(800°C)={ly.conductivity.k(1073.15):.3f} W/(m·K)"
        )
    print(
        f"  Total fired lining mass: {bom.total_mass_kg:.1f} kg "
        f"across {len(bom.castables)} cast placements:"
    )
    for ci in bom.castables:
        print(
            f"    - {ci.part:28s} ({ci.mix_name}): V={ci.volume_m3:.3f} m³, "
            f"dry={ci.dry_mass_kg:.1f} kg, water={ci.water_liters_lo:.1f} L"
        )
    print(f"  Statics kind={statics.kind!r}, stands={statics.stands}, missing={statics.missing!r}")
    print("  Engineering check findings:")
    for f in findings:
        print(f"    [{f.severity.upper():7s}] {f.code:32s}: {f.title}")

    return {
        "mixes": [m.id for m in spec.mixes],
        "total_fired_mass_kg": round(bom.total_mass_kg, 1),
        "total_castable_dry_kg": round(sum(c.dry_mass_kg for c in bom.castables), 1),
        "total_castable_water_l": round(sum(c.water_liters_lo for c in bom.castables), 1),
        "finding_codes": [f.code for f in findings],
    }


def main() -> None:
    s1 = run_stage1_bagged_fireclay_study()
    s2 = run_stage2_recipe_catalog()
    s3 = run_stage3_wall_assemblies()
    s4 = run_stage4_skfem_3phase_rve()
    s5 = run_stage5_diy_test_kiln_v2_integration()

    out_dir = ROOT / "scratch" / "castables"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "study_results.json"
    out_file.write_text(
        json.dumps(
            {
                "stage1_bagged_fireclay": s1,
                "stage2_studio_catalog": s2,
                "stage3_wall_assemblies": s3,
                "stage4_skfem_3phase_rve": s4,
                "stage5_v2_diy_test_kiln": s5,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nSaved structured study summary to {out_file.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
