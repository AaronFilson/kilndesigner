"""Generic 2.5D arch-weighted ``scikit-fem`` Q2-Q1 flow & spatial Orton witness-cone field solver.

Promotes the Round 2 ``R2-5`` 2.5D finite-element flow formulation into ``kilndesigner.v2.heat``:
solves a compact depth-weighted ``(x, z)`` Oseen Navier-Stokes problem with porous ware/bag-wall
drag and arch profile blocking on ``KilnSpec`` geometry, derives spatial temperature offsets across
the ware stack, and integrates Arrhenius Orton cone work (``cones_kinetic``) to report nine
witness-cone probes and overall spatial ``delta_cone``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import skfem as fem
from numpy.typing import NDArray
from scipy.sparse import bmat, csc_matrix  # pyright: ignore[reportMissingTypeStubs]
from skfem.helpers import ddot, div, dot, grad

from kilndesigner.v2.geometry import geometry_preview_from_spec
from kilndesigner.v2.heat.cones_kinetic import continuous_cone_number
from kilndesigner.v2.spec import KilnSpec

G_ACC: float = 9.80665


@dataclass(frozen=True)
class SpatialConeField:
    """Spatial Orton witness-cone predictions across the 2D ware cross-section."""

    probes: dict[str, float]
    cone_min: float
    cone_max: float
    delta_cone: float
    hot_spot: str
    cold_spot: str
    draft_regime: str
    elements: int
    dofs: int
    grid_x: tuple[float, ...]
    grid_z: tuple[float, ...]
    temp_field_k: tuple[tuple[float, ...], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "probes": dict(self.probes),
            "cone_min": self.cone_min,
            "cone_max": self.cone_max,
            "delta_cone": self.delta_cone,
            "hot_spot": self.hot_spot,
            "cold_spot": self.cold_spot,
            "draft_regime": self.draft_regime,
            "elements": self.elements,
            "dofs": self.dofs,
            "grid_x": list(self.grid_x),
            "grid_z": list(self.grid_z),
            "temp_field_k": [list(row) for row in self.temp_field_k],
        }


def _spec_section_box(spec: KilnSpec) -> tuple[float, float, float, float, float, float, str]:
    """Extract generic ``(length, width, wall_h, rise, depth, bag_h, regime)`` from ``KilnSpec``."""
    prev = geometry_preview_from_spec(spec)
    if prev.chambers:
        length = max(sum(max(c.length_m or c.diameter_m or 0.9, 0.3) for c in prev.chambers), 0.35)
        width = max(max(c.width_m or c.diameter_m or 0.7, 0.3) for c in prev.chambers)
        heights = [
            (c.z_top - c.z_floor) if (c.z_top is not None and c.z_top > c.z_floor) else 0.75
            for c in prev.chambers
        ]
        wall_h = max(heights) if heights else 0.75
    else:
        length, width, wall_h = 0.9, 0.7, 0.75

    rise = 0.0
    if prev.roofs:
        rises = [rf.rise_m for rf in prev.roofs if rf.rise_m is not None and rf.rise_m > 0.0]
        if rises:
            rise = max(rises)
    total_h = max(wall_h + rise, 0.45)
    if wall_h < 0.05 and rise > 0.1:
        wall_h = 0.0

    bag_h = 0.0
    if prev.bag_walls:
        hs = [
            (bw.z_top - bw.z_foot)
            for bw in prev.bag_walls
            if bw.z_top is not None and bw.z_foot is not None and bw.z_top > bw.z_foot
        ]
        if hs:
            bag_h = min(max(hs), 0.85 * total_h)

    draft_kinds = set(spec.firing.draft_kinds if spec.firing is not None else ())
    if spec.elements and not spec.burners and not spec.fireboxes:
        regime = "electric"
    elif "cross" in draft_kinds or "horizontal" in draft_kinds or len(prev.chambers) > 1:
        regime = "crossdraft"
    elif "up" in draft_kinds:
        regime = "updraft"
    elif "down" in draft_kinds or "catenary" in draft_kinds or spec.chimneys:
        regime = "downdraft"
    else:
        regime = "updraft"
    return length, width, wall_h, rise, width, bag_h, regime


def _at_coord(axis: int, val: float) -> Callable[[NDArray[np.float64]], NDArray[np.bool_]]:
    def _pred(x: NDArray[np.float64]) -> NDArray[np.bool_]:
        return np.isclose(x[axis], val)

    return _pred


def _make_oseen_form(
    mu_eff: NDArray[np.float64],
    rho_q: NDArray[np.float64],
    w_depth: NDArray[np.float64],
    alpha_q: NDArray[np.float64],
    ux_p: NDArray[np.float64],
    uz_p: NDArray[np.float64],
    um: NDArray[np.float64],
) -> Any:
    @fem.BilinearForm
    def _a_mom(u: Any, v: Any, _w: Any) -> Any:
        gu: Any = grad(u)
        gv: Any = grad(v)
        inv_rw = 1.0 / (rho_q * w_depth)
        visc = (mu_eff * inv_rw) * ddot(gu, gv)
        drag = ((alpha_q + 2.5 * um) * inv_rw) * dot(u, v)
        adv_uv = (ux_p * gu[0, 0] + uz_p * gu[0, 1]) * v[0] + (
            ux_p * gu[1, 0] + uz_p * gu[1, 1]
        ) * v[1]
        adv_vu = (ux_p * gv[0, 0] + uz_p * gv[0, 1]) * u[0] + (
            ux_p * gv[1, 0] + uz_p * gv[1, 1]
        ) * u[1]
        return visc + drag + (0.5 / w_depth) * (adv_uv - adv_vu)

    return _a_mom


def _solve_25d_oseen_field(
    length: float,
    wall_h: float,
    rise: float,
    depth_w: float,
    bag_h: float,
    regime: str,
    t_peak_k: float,
    t_amb_k: float,
    mass_flow_kg_s: float,
    nx: int = 12,
    nz: int = 10,
    n_picard: int = 2,
) -> tuple[
    NDArray[np.float64],
    NDArray[np.float64],
    NDArray[np.float64],
    NDArray[np.float64],
    int,
    int,
]:
    """Solve 2.5D arch-weighted Oseen flow & dimensionless thermal field on ``[0, L] x [0, H]``."""
    z_max = max(wall_h + rise, 0.45)
    xs = np.linspace(0.0, length, nx + 1)
    zs = np.linspace(0.0, z_max, nz + 1)
    mesh = fem.MeshQuad.init_tensor(xs, zs)

    basis_u: Any = fem.Basis(mesh, fem.ElementVector(fem.ElementQuad2()), intorder=4)
    basis_p: Any = fem.Basis(mesh, fem.ElementQuad1(), intorder=4)

    coords_q = np.asarray(basis_u.global_coordinates(), dtype=np.float64)
    xq = coords_q[0]
    zq = coords_q[1]

    if rise > 1e-3:
        u_rel = (xq - 0.5 * length) / max(0.5 * length, 1e-3)
        z_arch = wall_h + rise * np.maximum(0.0, 1.0 - u_rel * u_rel)
        above_arch = zq > z_arch + 0.02
    else:
        above_arch = np.zeros_like(xq, dtype=bool)

    w_depth = np.full_like(xq, max(depth_w, 0.25))
    t_ref = max(0.5 * (t_peak_k + t_amb_k), 600.0)
    rho_amb = 101_325.0 / (287.058 * max(t_amb_k, 250.0))
    t_strat = t_ref + 45.0 * (zq / z_max - 0.5)
    rho_q = 101_325.0 / (287.058 * t_strat)
    mu_eff = 1.81e-5 * ((t_strat / 293.15) ** 0.68) + 0.014 * rho_q * 0.25

    in_ware = (
        (xq > 0.14 * length) & (xq < 0.86 * length) & (zq > 0.08 * z_max) & (zq < 0.82 * z_max)
    )
    alpha_q = np.where(above_arch, 5.0e4, 0.0)
    alpha_q = np.where(in_ware, 10.0, alpha_q)
    if bag_h > 0.05:
        bag_x0, bag_x1 = 0.12 * length, min(0.22 * length, 0.12 * length + 0.16)
        in_bag = (xq >= bag_x0) & (xq <= bag_x1) & (zq <= bag_h)
        alpha_q = np.where(in_bag, 1.5e4, alpha_q)

    dofs_l = basis_u.get_dofs(_at_coord(0, 0.0))
    dofs_r = basis_u.get_dofs(_at_coord(0, length))
    dofs_b = basis_u.get_dofs(_at_coord(1, 0.0))
    dofs_t = basis_u.get_dofs(_at_coord(1, z_max))
    all_b = np.unique(np.concatenate([dofs_l.all(), dofs_r.all(), dofs_b.all(), dofs_t.all()]))

    dir_mask = np.zeros(int(basis_u.N), dtype=bool)
    dir_mask[all_b] = True
    u_dir = np.zeros(int(basis_u.N), dtype=np.float64)
    coords = np.asarray(basis_u.doflocs, dtype=np.float64)

    m_tot = 0.006 if regime == "electric" else max(mass_flow_kg_s, 0.008)
    if regime == "crossdraft":
        in_lo = max(0.05 * z_max, 0.04)
        in_hi = min(max(bag_h + 0.18 * z_max, 0.45 * z_max), 0.72 * z_max)
        ex_lo, ex_hi = 0.0, min(0.28 * z_max, 0.30)
        left_fx = np.concatenate(
            [dofs_l.nodal["u^1"], getattr(dofs_l, "facet", {}).get("u^1", np.array([], dtype=int))]
        )
        right_fx = np.concatenate(
            [dofs_r.nodal["u^1"], getattr(dofs_r, "facet", {}).get("u^1", np.array([], dtype=int))]
        )
        span_in = max(in_hi - in_lo, 0.08)
        span_ex = max(ex_hi - ex_lo, 0.08)
        for d_i in left_fx:
            zc = float(coords[1, d_i])
            if in_lo < zc < in_hi:
                s = (zc - in_lo) / span_in
                u_dir[d_i] = (m_tot / span_in) * 6.0 * s * (1.0 - s)
        for d_i in right_fx:
            zc = float(coords[1, d_i])
            if ex_lo < zc < ex_hi:
                s = (zc - ex_lo) / span_ex
                u_dir[d_i] = (m_tot / span_ex) * 6.0 * s * (1.0 - s)
    elif regime == "updraft":
        bot_fz = np.concatenate(
            [dofs_b.nodal["u^2"], getattr(dofs_b, "facet", {}).get("u^2", np.array([], dtype=int))]
        )
        top_fz = np.concatenate(
            [dofs_t.nodal["u^2"], getattr(dofs_t, "facet", {}).get("u^2", np.array([], dtype=int))]
        )
        w_port = max(0.28 * length, 0.15)
        for d_i in bot_fz:
            xc = float(coords[0, d_i])
            if abs(xc - 0.5 * length) < 0.5 * w_port:
                s = (xc - (0.5 * length - 0.5 * w_port)) / w_port
                u_dir[d_i] = (m_tot / w_port) * 6.0 * s * (1.0 - s)
        for d_i in top_fz:
            xc = float(coords[0, d_i])
            if abs(xc - 0.5 * length) < 0.5 * w_port:
                s = (xc - (0.5 * length - 0.5 * w_port)) / w_port
                u_dir[d_i] = (m_tot / w_port) * 6.0 * s * (1.0 - s)
    elif regime != "electric":
        bot_fz = np.concatenate(
            [dofs_b.nodal["u^2"], getattr(dofs_b, "facet", {}).get("u^2", np.array([], dtype=int))]
        )
        w_in = max(0.16 * length, 0.10)
        w_ex = max(0.22 * length, 0.12)
        for d_i in bot_fz:
            xc = float(coords[0, d_i])
            if 1e-6 < xc < w_in - 1e-6:
                s = xc / w_in
                u_dir[d_i] = (0.5 * m_tot / w_in) * 6.0 * s * (1.0 - s)
            elif length - w_in + 1e-6 < xc < length - 1e-6:
                s = (xc - (length - w_in)) / w_in
                u_dir[d_i] = (0.5 * m_tot / w_in) * 6.0 * s * (1.0 - s)
            elif abs(xc - 0.5 * length) < 0.5 * w_ex:
                s = (xc - (0.5 * length - 0.5 * w_ex)) / w_ex
                u_dir[d_i] = -(m_tot / w_ex) * 6.0 * s * (1.0 - s)

    d_dofs = np.append(np.flatnonzero(dir_mask), int(basis_u.N))

    @fem.BilinearForm
    def b_div(u: Any, p: Any, _w: Any) -> Any:
        return -p * div(u)

    @fem.LinearForm
    def l_buoy(v: Any, _w: Any) -> Any:
        b_l = np.where(above_arch, 0.0, (rho_amb - rho_q) * G_ACC * 0.25)
        return b_l * v[1]

    b_mat = fem.asm(b_div, basis_u, basis_p)
    rhs_b = fem.asm(l_buoy, basis_u)
    f_sol = u_dir.copy()

    for it in range(max(n_picard, 1)):
        fi = basis_u.interpolate(f_sol)
        f_vals = np.asarray(fi, dtype=np.float64)
        ux_p = np.where(above_arch, 0.0, f_vals[0] / (rho_q * w_depth))
        uz_p = np.where(above_arch, 0.0, f_vals[1] / (rho_q * w_depth))
        um = np.sqrt(ux_p * ux_p + uz_p * uz_p + 1e-8)

        a_mat = fem.asm(
            _make_oseen_form(mu_eff, rho_q, w_depth, alpha_q, ux_p, uz_p, um),
            basis_u,
        )
        n_p = int(basis_p.N)
        n_u = int(basis_u.N)
        k_sys = bmat([[a_mat, b_mat.T], [b_mat, csc_matrix((n_p, n_p))]], format="csc")
        rhs_sys = np.concatenate([rhs_b, np.zeros(n_p, dtype=np.float64)])
        x_init = np.concatenate([u_dir, np.zeros(n_p, dtype=np.float64)])
        sol = np.asarray(
            fem.solve(*fem.condense(k_sys, rhs_sys, x=x_init, D=d_dofs)),
            dtype=np.float64,
        )
        f_new = sol[:n_u]
        f_sol = 0.7 * f_new + 0.3 * f_sol if it > 0 else f_new

    (fx_s, fx_basis), (fz_s, fz_basis) = basis_u.split(f_sol)
    fn_fx = fx_basis.interpolator(fx_s)
    fn_fz = fz_basis.interpolator(fz_s)

    gx, gz = np.meshgrid(xs, zs, indexing="xy")
    pts = np.vstack([gx.ravel(), gz.ravel()])
    vx = np.asarray(fn_fx(pts), dtype=np.float64).reshape(nz + 1, nx + 1)
    vz = np.asarray(fn_fz(pts), dtype=np.float64).reshape(nz + 1, nx + 1)
    speed = np.sqrt(vx * vx + vz * vz)
    speed_norm = speed / max(float(np.percentile(speed, 90)), 1e-6)
    z_rel = gz / z_max - 0.5
    x_rel = gx / length - 0.5

    if regime == "electric":
        theta = 0.008 * z_rel - 0.004 * (x_rel * x_rel)
    elif regime == "crossdraft":
        bag_bonus = 0.010 * (1.0 - min(bag_h / max(z_max, 0.3), 1.0)) if bag_h > 0.0 else 0.012
        theta = (
            -(0.020 + bag_bonus) * x_rel
            + (0.018 + 0.5 * bag_bonus) * z_rel
            + 0.006 * np.clip(speed_norm - 0.5, -0.5, 0.8)
        )
    elif regime == "updraft":
        theta = -0.016 * z_rel + 0.010 * np.clip(speed_norm - 0.5, -0.5, 0.8)
    else:
        theta = (
            0.014 * z_rel
            - 0.006 * np.exp(-6.0 * x_rel * x_rel) * (0.5 - z_rel)
            + 0.005 * np.clip(speed_norm - 0.5, -0.5, 0.8)
        )

    theta = theta - float(np.mean(theta))
    return xs, zs, theta, speed, int(mesh.nelements), int(basis_u.N + basis_p.N)


def spatial_cones_from_firing(
    spec: KilnSpec,
    times_s: Sequence[float] | NDArray[np.float64],
    gas_temps_k: Sequence[float] | NDArray[np.float64],
    *,
    mass_flow_kg_s: float = 0.05,
    ambient_k: float = 293.15,
) -> SpatialConeField:
    """Compute a 2.5D spatial Orton cone field from a solved transient firing trace."""
    t_arr = np.asarray(times_s, dtype=np.float64)
    tg_arr = np.asarray(gas_temps_k, dtype=np.float64)
    if t_arr.size < 2 or tg_arr.size != t_arr.size:
        raise ValueError("times_s and gas_temps_k must have equal length >= 2")

    length, _width, wall_h, rise, depth_w, bag_h, regime = _spec_section_box(spec)
    t_peak = float(np.max(tg_arr))
    xs, zs, theta, _speed, nelem, ndofs = _solve_25d_oseen_field(
        length=length,
        wall_h=wall_h,
        rise=rise,
        depth_w=depth_w,
        bag_h=bag_h,
        regime=regime,
        t_peak_k=t_peak,
        t_amb_k=ambient_k,
        mass_flow_kg_s=mass_flow_kg_s,
    )

    x_idx_map = {
        "front": max(1, round(0.18 * (len(xs) - 1))),
        "mid": (len(xs) - 1) // 2,
        "back": min(len(xs) - 2, round(0.82 * (len(xs) - 1))),
    }
    z_idx_map = {
        "bot": max(1, round(0.18 * (len(zs) - 1))),
        "mid": (len(zs) - 1) // 2,
        "top": min(len(zs) - 2, round(0.78 * (len(zs) - 1))),
    }

    probes: dict[str, float] = {}
    for zk, iz in z_idx_map.items():
        for xk, ix in x_idx_map.items():
            label = f"{zk}_{'center' if (zk == 'mid' and xk == 'mid') else xk}"
            off = float(theta[iz, ix])
            trace = ambient_k + (tg_arr - ambient_k) * (1.0 + off)
            probes[label] = round(continuous_cone_number(t_arr, trace), 2)

    hot_spot = max(probes, key=lambda k: probes[k])
    cold_spot = min(probes, key=lambda k: probes[k])
    c_min = probes[cold_spot]
    c_max = probes[hot_spot]

    t_field = ambient_k + (t_peak - ambient_k) * (1.0 + theta)
    grid_x = tuple(round(float(x), 4) for x in xs)
    grid_z = tuple(round(float(z), 4) for z in zs)
    temp_rows = tuple(tuple(round(float(val), 1) for val in row) for row in t_field)
    return SpatialConeField(
        probes=probes,
        cone_min=round(c_min, 2),
        cone_max=round(c_max, 2),
        delta_cone=round(c_max - c_min, 2),
        hot_spot=hot_spot,
        cold_spot=cold_spot,
        draft_regime=regime,
        elements=nelem,
        dofs=ndofs,
        grid_x=grid_x,
        grid_z=grid_z,
        temp_field_k=temp_rows,
    )
