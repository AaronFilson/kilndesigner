"""v2 statics: negative cases N1, N2, N3, and N6 on pure ``KilnSpec`` and v2 solvers.

Migrated onto ``examples/archive/design2/`` reference ``KilnSpec`` records, ``statics_from_spec``,
and pure solver primitives (``arch``, ``dome``, ``rigid``) without any legacy ``model`` or
``examples/olsen/`` dependencies (ADR 0009, ADR 0017, ADR 0018).
"""

from __future__ import annotations

import math
from dataclasses import replace
from functools import cache

import pytest

from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    KilnSpec,
    LiningSpec,
    RoofSpec,
    load_spec,
)
from kilndesigner.v2.statics import arch, dome, rigid, sources
from kilndesigner.v2.statics.from_spec import statics_band_from_spec, statics_from_spec
from kilndesigner.v2.statics.types import G

IN = 0.0254

ARCHED_DESIGN2_SPECS = (
    "fast-fire",
    "fast-fire-anderson",
    "kahler-salt",
    "kato-coal",
    "olsen-crossdraft-36",
)


@cache
def _design2(name: str) -> KilnSpec:
    return load_spec(DEFAULT_DESIGN2_DIR / f"{name}.yaml")


@cache
def _least_arch(phi: float) -> float:
    """Least ``t/R`` of a circular arch of half-angle ``phi`` (40 voussoirs, fixed supports)."""
    return arch.least_thickness(1.0, phi, 2000.0, 0.6, voussoirs=40, tol=1e-4)


def _band(value: float) -> Band:
    return Band(lo=value, hi=value, nominal=value)


def _point(band: Band | None, label: str) -> float:
    assert band is not None, f"missing band for {label}"
    return band.point


def _density(library_id: str | None, label: str) -> float:
    assert library_id is not None, f"missing library id for {label}"
    return sources.density(library_id)


def _acting_roof_ring(rf: RoofSpec) -> tuple[float, float]:
    """Return ``(thickness_m, density_kg_m3)`` for the primary acting roof ring."""
    layers = [la for lin in rf.linings for la in lin.layers]
    assert layers, f"roof {rf.name!r} has no layers"
    if any(la.role == "ring" for la in layers):
        acting = [la for la in layers if la.role == "ring"]
    else:
        acting = [layers[0]]
        for la in layers[1:]:
            if la.bonded is True:
                acting.append(la)
            else:
                break
    thickness = sum(_point(la.thickness, f"{rf.name} ring thickness") for la in acting)
    density = _density(acting[0].library, f"{rf.name} ring")
    return thickness, density


def _springing_z(rf: RoofSpec) -> float:
    assert rf.springings, f"roof {rf.name!r} has no springings"
    return sum(_point(sp.z, f"{rf.name}.{sp.name}.z") for sp in rf.springings) / len(rf.springings)


def _arch_ring_from_spec(spec: KilnSpec) -> arch.ArchRing:
    ch = spec.chambers[0]
    rf = spec.roofs[0]
    span_band = ch.length if rf.spans == "along" else ch.width
    span = _point(span_band, f"{spec.id} span")
    if rf.rise is not None:
        rise = _point(rf.rise, f"{spec.id} rise")
    else:
        z_crown = _point(rf.z_crown, f"{spec.id} z_crown")
        rise = z_crown - _springing_z(rf)
    thickness, density = _acting_roof_ring(rf)
    return arch.ArchRing.from_span_rise(
        span=span,
        rise=min(rise, span / 2.0),
        thickness=thickness,
        density=density,
        depth=1.0,
        voussoirs=40,
    )


def _replace_roof_thickness(lining: LiningSpec, thickness_m: float) -> LiningSpec:
    b = _band(thickness_m)
    first = replace(lining.layers[0], thickness=b)
    return replace(lining, total_thickness=b, layers=(first, *lining.layers[1:]))


# ------------------------------------------------------------------------------------------ N1


def test_n1_published_arch_least_thickness() -> None:
    """Published ``arch.least_thickness``: 0.1075 for a semicircle, ~0.0012 at 28.07 deg."""
    assert _least_arch(math.pi / 2) == pytest.approx(0.1075, rel=3e-3)
    assert _least_arch(math.radians(28.07)) == pytest.approx(0.0012, abs=2e-4)


def test_n1_design2_arched_reference_kilns_above_least_thickness() -> None:
    """Every arched reference ``KilnSpec`` in ``examples/archive/design2/`` passing
    ``statics_from_spec`` has a printed ``ArchRing`` thickness-to-centre-radius ratio safely above
    ``least_thickness``."""
    ratios: dict[str, float] = {}
    for name in ARCHED_DESIGN2_SPECS:
        spec = _design2(name)
        res = statics_from_spec(spec)
        assert res.missing is None, name
        assert res.stands == {"cold": True, "hot": True}, name
        assert res.all_stand is True, name

        ring = _arch_ring_from_spec(spec)
        rc = ring.radius + ring.thickness / 2.0
        ratio = (ring.thickness / rc) / _least_arch(ring.half_angle)
        assert ratio > 1.0, name
        ratios[name] = ratio

    assert ratios["kato-coal"] == pytest.approx(2.13, abs=0.05)
    for flat_name in ("fast-fire", "fast-fire-anderson", "kahler-salt", "olsen-crossdraft-36"):
        assert ratios[flat_name] > 20.0


# ------------------------------------------------------------------------------------------ N2


def _singh_hemisphere(spec: KilnSpec, thickness_m: float) -> KilnSpec:
    """Mutate ``singh-coal`` into a hemisphere (``rise = diameter / 2``) of ``thickness_m``."""
    ch = spec.chambers[0]
    rf = spec.roofs[0]
    half_d = _point(ch.diameter, "singh-coal diameter") / 2.0
    new_lining = _replace_roof_thickness(rf.linings[0], thickness_m)
    new_roof = replace(
        rf,
        rise=_band(half_d),
        z_crown=None,
        linings=(new_lining, *rf.linings[1:]),
    )
    return replace(spec, roofs=(new_roof, *spec.roofs[1:]))


def test_n2_published_dome_least_thickness() -> None:
    """Published ``dome.least_thickness`` criteria and ``singh-coal`` as built."""
    assert dome.least_thickness(1.0, math.pi / 2, 2000.0, 0.6, True, rings=40) == pytest.approx(
        0.0428, abs=5e-4
    )
    singh_lunes = dome.least_thickness(1.0, math.radians(59.5), 2000.0, 0.6, False, rings=40)
    assert singh_lunes == pytest.approx(0.040, abs=1e-3)
    assert dome.least_thickness(1.0, math.radians(59.5), 2000.0, 0.6, True, rings=40) < 1e-3

    sc = _design2("singh-coal")
    res = statics_from_spec(sc)
    assert res.kind == "dome of revolution"
    assert res.stands == {"cold": True, "hot": True}
    assert res.all_stand is True

    ch = sc.chambers[0]
    rf = sc.roofs[0]
    diameter = _point(ch.diameter, "singh-coal diameter")
    rise = _point(rf.rise, "singh-coal rise")
    t, rho = _acting_roof_ring(rf)
    shell = dome.DomeShell.from_span_rise(diameter, rise, t, rho, rings=40)
    ratio = shell.thickness / (shell.radius + shell.thickness / 2.0)
    assert math.degrees(shell.springing) == pytest.approx(59.5, abs=0.1)
    assert ratio > 2.0 * singh_lunes


def test_n2_singh_coal_thinned_hemisphere() -> None:
    """N2: ``singh-coal`` raised to a hemisphere 1 in (0.0254 m) thick fails cold and hot;
    at 2.5 in (0.0635 m) thick it stands cold."""
    sc = _design2("singh-coal")

    thin = statics_from_spec(_singh_hemisphere(sc, 1.0 * IN))
    assert thin.kind == "dome of revolution"
    assert thin.stands == {"cold": False, "hot": False}
    assert thin.all_stand is False

    mid = statics_from_spec(_singh_hemisphere(sc, 2.5 * IN))
    assert mid.kind == "dome of revolution"
    assert mid.stands["cold"] is True


# ------------------------------------------------------------------------------------------ N3


def _walls_alone(spec: KilnSpec, held: str) -> tuple[float, bool]:
    """Evaluate ``arch.on_walls`` directly from a ``KilnSpec``'s ring and side-wall dimensions."""
    ch = spec.chambers[0]
    rf = spec.roofs[0]
    ring = _arch_ring_from_spec(spec)
    z_floor = _point(ch.z_floor, f"{spec.id} z_floor")
    height = _springing_z(rf) - z_floor
    side_wall = next(w for w in ch.walls if "left" in w.faces or "all" in w.faces)
    wall_t = _point(side_wall.layers[0].thickness, f"{spec.id} wall thickness")
    wall_rho = _density(side_wall.layers[0].library, f"{spec.id} wall")
    courses = max(1, round(height / sources.COURSE.value))
    mu_cold = sources.MU_COLD.value
    bare_ratio = (
        arch.thrust(ring, mu_cold, 1).value * height / (wall_rho * G * wall_t * height * wall_t / 2)
    )
    sec = arch.on_walls(ring, wall_t, height, wall_rho, courses, held)
    ok = (
        rigid.solve(rigid.Problem(sec, (mu_cold,) * len(sec.joints))).status is rigid.Status.OPTIMAL
    )
    return bare_ratio, ok


def test_n3_fast_fire_unrestrained_walls_overturn() -> None:
    """N3: ``fast-fire`` restrained stands cold and hot; its 4.5 in IFB walls standing alone
    (``arch.on_walls(..., held='none')``) overturn cold, whereas ``held='frame'`` stands."""
    ff = _design2("fast-fire")
    ref = statics_from_spec(ff)
    assert ref.stands == {"cold": True, "hot": True}
    assert ref.all_stand is True

    # from_spec._restraint_kind defaults elevated vaults with restraints=() to "frame"
    # (consistent with fast-fire-anderson), so unrestrained lone-wall overturning is checked
    # via arch.on_walls(..., held="none") on fast-fire's KilnSpec geometry.
    assert statics_from_spec(replace(ff, restraints=())).stands == {"cold": True, "hot": True}

    bare_ff, stands_none = _walls_alone(ff, "none")
    _, stands_frame = _walls_alone(ff, "frame")
    assert bare_ff > 5.0
    assert stands_none is False
    assert stands_frame is True

    bare_kato, kato_none = _walls_alone(_design2("kato-coal"), "none")
    assert bare_kato < 1.0
    assert kato_none is True


# ------------------------------------------------------------------------------------------ N6


def _thin_crossing_shell(spec: KilnSpec, thickness_m: float) -> KilnSpec:
    roofs = tuple(
        replace(rf, linings=(_replace_roof_thickness(rf.linings[0], thickness_m), *rf.linings[1:]))
        for rf in spec.roofs
    )
    return replace(spec, roofs=roofs)


def test_n6_church_skaelskor_stands_and_thinned_crossing_falls() -> None:
    """N6: ``church-skaelskor`` passes strict ``statics_from_spec``; thinned to 1.5 in
    (0.0381 m) it fails cold at the high-rise band corner, and thinned to 1.0 in (0.0254 m)
    it fails cold at the nominal point spec."""
    ck = _design2("church-skaelskor")
    ref = statics_from_spec(ck)
    assert ref.kind == "crossing vault"
    assert ref.stands == {"cold": True, "hot": True}
    assert ref.all_stand is True

    ch = ck.chambers[0]
    t_ref, _ = _acting_roof_ring(ck.roofs[0])
    max_span = max(
        _point(ch.width, "church-skaelskor width"),
        _point(ch.length, "church-skaelskor length"),
    )
    assert t_ref / (max_span / 2.0) > 0.084

    thin_15_hi = statics_band_from_spec(_thin_crossing_shell(ck, 1.5 * IN))["hi"]
    assert thin_15_hi.kind == "crossing vault"
    assert thin_15_hi.stands["cold"] is False
    assert thin_15_hi.all_stand is False

    thin_10 = statics_from_spec(_thin_crossing_shell(ck, 1.0 * IN))
    assert thin_10.kind == "crossing vault"
    assert thin_10.stands["cold"] is False
    assert thin_10.all_stand is False
