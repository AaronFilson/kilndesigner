"""Tests for promoted Round 2 physics modules and catenary ray-geometry filtering."""

from __future__ import annotations

import json

import numpy as np
import pytest

from kilndesigner.v2.heat.cantera_psr import default_burnout_map, run_psr_chain_point
from kilndesigner.v2.heat.cones_kinetic import (
    continuous_cone_number,
    delta_cone,
    fit_cone_kinetics,
    format_cone_label,
)
from kilndesigner.v2.heat.fem25d import SpatialConeField, spatial_cones_from_firing
from kilndesigner.v2.heat.from_spec import cavity_from_spec
from kilndesigner.v2.heat.loss_bands import (
    handbook_entrance_band,
    morris_choice_ranking,
    thick_orifice_zeta,
    throat_k_re,
)
from kilndesigner.v2.report import design_spec_with_firing
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, load_spec


def test_orton_cone_kinetics_scale_accuracy() -> None:
    scale = fit_cone_kinetics()
    assert 40_000.0 < scale.ea_over_r < 95_000.0
    # Ramp at 60 C/h to Cone 10 end temperature (1305 C = 1578.15 K)
    t_hot = 1305.0 + 273.15
    temps = np.linspace(293.15, t_hot, 400)
    times = (temps - 293.15) / (60.0 / 3600.0)
    c_val = continuous_cone_number(times, temps)
    assert abs(c_val - 10.0) < 0.25

    cooler_temps = temps - 25.0
    assert delta_cone(times, temps, cooler_temps) > 0.3
    assert format_cone_label(-5.0) == "06"
    assert format_cone_label(10.0) == "10.0"


def test_loss_bands_and_morris_ranking() -> None:
    zeta_lam = thick_orifice_zeta(0.25, 2.0, 300.0)
    zeta_turb = thick_orifice_zeta(0.25, 2.0, 100_000.0)
    assert zeta_lam > zeta_turb > 10.0

    k_low_re = throat_k_re(400.0)
    k_hi_re = throat_k_re(20_000.0)
    assert k_low_re > k_hi_re > 1.0

    k_lo, k_hi = handbook_entrance_band()
    assert 0.4 <= k_lo <= k_hi <= 0.7

    ranked = morris_choice_ranking(
        [
            ("a.minor", "Minor choice", 10.0, 10.5, "h"),
            ("b.major", "Major choice", 8.0, 12.0, "h"),
        ]
    )
    assert len(ranked) == 2
    assert ranked[0].path == "b.major"
    assert ranked[0].mu_star == pytest.approx(4.0)
    assert ranked[0].to_dict()["path"] == "b.major"


def test_cantera_psr_burnout_surface() -> None:
    import cantera as ct  # pyright: ignore[reportMissingTypeStubs]

    g = ct.Solution("gri30.yaml")
    pt_rich = run_psr_chain_point(g, 1150.0, lam=0.88, tau_fb_s=0.18, tau_ch_s=0.45)
    pt_lean = run_psr_chain_point(g, 1150.0, lam=1.25, tau_fb_s=0.70, tau_ch_s=0.80)
    assert pt_rich.x_co_exit > pt_lean.x_co_exit
    assert abs(pt_rich.f_fb + pt_rich.f_ch + pt_rich.f_unburned - 1.0) < 1e-6

    bmap = default_burnout_map()
    f_fb, f_ch, f_unb, x_co = bmap.evaluate(0.95, 0.30)
    assert 0.0 <= f_fb <= 1.0
    assert abs(f_fb + f_ch + f_unb - 1.0) < 1e-6
    assert x_co >= 0.0


@pytest.mark.parametrize(
    "name",
    ["template-catenary-gas.yaml", "example-catenary-gas-kiln.yaml"],
)
def test_catenary_zero_area_triangles_filtered_and_fires_cleanly(name: str) -> None:
    spec = load_spec(DEFAULT_DESIGN2_DIR / name)
    cav = cavity_from_spec(spec)
    assert len(cav.zones) >= 4
    report, firing = design_spec_with_firing(spec, run_firing=True, resolve=True, n_rays=800)
    assert firing is not None
    assert report.statics is not None
    assert report.statics.all_stand is True
    assert report.spatial_cones is not None
    json.dumps(report.to_dict(), allow_nan=False)


def test_fem25d_spatial_cones_across_regimes() -> None:
    spec = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    times = np.linspace(0.0, 4.0 * 3600.0, 30)
    temps = 293.15 + (1578.15 - 293.15) * (times / times[-1]) ** 0.85
    field = spatial_cones_from_firing(spec, times, temps, mass_flow_kg_s=0.08)
    assert isinstance(field, SpatialConeField)
    assert len(field.probes) == 9
    assert field.cone_max >= field.cone_min
    assert field.delta_cone >= 0.0
    assert field.elements > 0
    assert field.dofs > 0
    json.dumps(field.to_dict(), allow_nan=False)
