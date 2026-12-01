"""v2's rays (`heat/rays.py`): Monte Carlo view factors and grey-gas exchange areas on
trimesh + Embree, closed by Larsen & Howell's smoothing; checked against `radiation.py`'s exact
factors, a sphere's closed form, Cauchy's mean chord and a half shadow, and pure `KilnSpec`
cavities (`from_spec.cavity_from_spec`)."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
import trimesh  # pyright: ignore[reportMissingTypeStubs]

from kilndesigner.thermal.radiation import BOX_FACES, box, covered
from kilndesigner.v2.heat import rays
from kilndesigner.v2.heat.from_spec import cavity_from_spec
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, load_spec

IN = 0.0254
N = 100_000


def _arch_arc_and_area(span: float, rise: float) -> tuple[float, float]:
    """Arc length and segment area of a circular-segment arch."""
    r = (span**2 / 4.0 + rise**2) / (2.0 * rise)
    half = math.asin(span / (2.0 * r))
    return 2.0 * r * half, r * r * half - 0.5 * span * (r - rise)


def _quad(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
    p3: tuple[float, float, float],
) -> np.ndarray[Any, np.dtype[np.float64]]:
    return np.array([[p0, p1, p2], [p0, p2, p3]], dtype=np.float64)


def _cube_zones() -> list[rays.Zone]:
    """A unit cube [-0.5, 0.5]^2 x [0, 1] with inward normals, named like `radiation.box`."""
    faces = {
        "left": _quad((-0.5, -0.5, 0.0), (-0.5, 0.5, 0.0), (-0.5, 0.5, 1.0), (-0.5, -0.5, 1.0)),
        "right": _quad((0.5, -0.5, 0.0), (0.5, -0.5, 1.0), (0.5, 0.5, 1.0), (0.5, 0.5, 0.0)),
        "front": _quad((-0.5, -0.5, 0.0), (-0.5, -0.5, 1.0), (0.5, -0.5, 1.0), (0.5, -0.5, 0.0)),
        "back": _quad((-0.5, 0.5, 0.0), (0.5, 0.5, 0.0), (0.5, 0.5, 1.0), (-0.5, 0.5, 1.0)),
        "floor": _quad((-0.5, -0.5, 0.0), (0.5, -0.5, 0.0), (0.5, 0.5, 0.0), (-0.5, 0.5, 0.0)),
        "roof": _quad((-0.5, -0.5, 1.0), (-0.5, 0.5, 1.0), (0.5, 0.5, 1.0), (0.5, -0.5, 1.0)),
    }
    return [rays.Zone(name, faces[name]) for name in BOX_FACES]


@pytest.fixture(scope="module")
def cube() -> rays.Rays:
    zones = sorted(_cube_zones(), key=lambda z: BOX_FACES.index(z.name))
    return rays.trace(zones, rays=N, volume=1.0)


def test_embree_traces_the_rays() -> None:
    mesh: Any = trimesh.creation.box()
    assert type(mesh.ray).__module__ == "trimesh.ray.ray_pyembree"


def test_the_cubes_factors_match_the_exact_ones(cube: rays.Rays) -> None:
    """Howell C-11 and C-14 (`radiation.box`): within 3e-3 at 10⁵ rays a face (1/√N noise), and
    the closure makes summation and reciprocity exact."""
    exact = box(1, 1, 1).view
    assert np.abs(cube.raw - exact).max() < 3e-3
    closed = cube.view()  # radiation.Enclosure refuses anything not closed to 1e-9
    assert np.abs(closed.view - exact).max() < 3e-3
    assert cube.lost == 0


def test_cauchys_mean_chord_is_4v_over_a(cube: rays.Rays) -> None:
    """In the thin-gas limit Σ g s_i = 4kV (Cauchy: Σ A_i·mean chord_i = 4V; Lienhard Table
    10.4's L₀ = 2ℓ/3 for a cube)."""
    k = 1e-3
    _, gs = cube.exchange(k)
    assert gs.sum() == pytest.approx(4 * k * 1.0, rel=5e-3)
    traced = rays.trace(_cube_zones(), rays=N)  # the volume from the rays' chords
    assert traced.volume == pytest.approx(1.0, rel=5e-3)


def test_the_closure_is_exact_for_a_grey_gas(cube: rays.Rays) -> None:
    for k in (0.0, 0.3, 3.0):
        ss, gs = cube.exchange(k)
        assert np.abs(ss - ss.T).max() < 1e-14
        assert np.abs(ss.sum(axis=1) + gs - cube.areas).max() < 1e-12
        assert ss.min() >= 0
        assert gs.min() >= 0


@pytest.mark.parametrize("kd", [0.1, 1.0, 3.0])
def test_a_spheres_gas_absorptance(kd: float) -> None:
    """A grey gas in a sphere of diameter D absorbs ε = 1 − 2[1 − (1 + a)e^(−a)]/a² of the wall's
    diffuse emission, a = kD (a chord at θ to the normal is D cos θ; Derived)."""
    s: Any = trimesh.creation.icosphere(subdivisions=4, radius=0.5)
    wall = rays.Zone("wall", np.asarray(s.triangles)[:, [0, 2, 1]])
    r = rays.trace([wall], rays=N)
    _, gs = r.exchange(kd)
    eps = 1 - 2 * (1 - (1 + kd) * math.exp(-kd)) / kd**2
    assert gs[0] / r.areas[0] == pytest.approx(eps, abs=4e-3)


def test_a_half_shadow() -> None:
    """Two coaxial unit squares 1 m apart, a blocker just in front of half the receiver: by
    symmetry half the unobstructed factor (Howell C-11's 0.19982)."""

    def square(x0: float, x1: float, z: float, up: bool) -> rays.Zone:
        v = np.array([[x0, -0.5, z], [x1, -0.5, z], [x1, 0.5, z], [x0, 0.5, z]])
        f = [[0, 1, 2], [0, 2, 3]] if up else [[0, 2, 1], [0, 3, 2]]
        return rays.Zone(f"sq{z}{x0}", v[np.array(f)])

    emitter, receiver = square(-0.5, 0.5, 0.0, True), square(-0.5, 0.5, 1.0, False)
    blocker = square(-0.5, 0.0, 0.999, False)
    for zones, want in (([emitter, receiver], 0.19982), ([emitter, receiver, blocker], 0.09991)):
        r = rays.trace(zones, rays=200_000, closed=False)
        assert r.raw[0, 1] == pytest.approx(want, abs=3.5e-3)
        assert r.lost > 0
    with pytest.raises(rays.GeometryError, match="escaped"):
        rays.trace([emitter, receiver], rays=1000)


def test_the_engines_sprung_arch_against_the_covered_formula() -> None:
    """The fast-fire's sprung-arch cavity (`cavity_from_spec`): roof arc area, end-wall segment
    areas, closed-form volume, and Cauchy's mean-chord volume from the traced rays."""
    c = cavity_from_spec(load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml"))
    w, d, h, rise = c.chamber.width, c.chamber.length, c.chamber.height, c.chamber.roof_rise
    arc_length, segment_area = _arch_arc_and_area(w, rise)
    r = rays.trace(list(c.zones), rays=N)
    assert r.lost == 0
    a = dict(zip(r.names, r.areas, strict=True))
    assert a["roof"] == pytest.approx(arc_length * d, rel=2e-3)
    assert a["back"] == pytest.approx(w * h + segment_area, rel=2e-3)
    assert c.volume == pytest.approx(w * d * h + segment_area * d, rel=1e-6)
    assert r.volume == pytest.approx(c.volume, rel=5e-3)


def test_the_fast_fires_own_chamber_with_its_openings_and_setting() -> None:
    """The fast-fire's chamber from `KilnSpec` (`cavity_from_spec`): walls, the exit flues on the
    back wall, and a symmetric setting envelope (`rays.box_zone`). Closed; symmetric faces read
    symmetric."""
    c = cavity_from_spec(load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml"))
    assert [p.name for p in c.patches] == ["exit", "upper-exit"]
    setting = rays.box_zone("setting", (-0.20, -0.25, 0.20), (0.20, 0.25, 0.75))
    vol = c.volume - rays.box_volume((-0.20, -0.25, 0.20), (0.20, 0.25, 0.75))
    r = rays.trace([*c.zones, setting], c.patches, rays=50_000, volume=vol)
    assert r.lost == 0
    e = r.view()
    a = {n: float(x) for n, x in zip(r.names, r.areas, strict=True)}
    assert a["exit"] == pytest.approx(67.5 * IN**2)
    assert a["upper-exit"] == pytest.approx(101.25 * IN**2)
    w, h, rise = c.chamber.width, c.chamber.height, c.chamber.roof_rise
    _, segment_area = _arch_arc_and_area(w, rise)
    wall = w * h + segment_area
    assert a["back"] == pytest.approx(wall - 67.5 * IN**2 - 101.25 * IN**2, rel=2e-3)
    left, right = e.factor("left", "setting"), e.factor("right", "setting")
    assert left == pytest.approx(right, abs=0.01)
    assert np.abs(e.view - r.raw).max() < 0.01
    assert r.steps[0].name.startswith("Radiation between faces")


def _cylinder(names: tuple[str, ...], r: float, h: float) -> Any:
    """A closed cylinder's exact factors: floor to roof by coaxial discs (Lienhard Table 10.3
    case 3), the rest by summation and reciprocity."""
    from kilndesigner.thermal.radiation import Enclosure, coaxial_discs

    disc, side = math.pi * r * r, 2 * math.pi * r * h
    f_fr = coaxial_discs(r, r, h)
    f_ws = disc * (1 - f_fr) / side
    f = {("floor", "roof"): f_fr, ("floor", "wall"): 1 - f_fr, ("roof", "floor"): f_fr,
         ("roof", "wall"): 1 - f_fr, ("wall", "floor"): f_ws, ("wall", "roof"): f_ws,
         ("wall", "wall"): 1 - 2 * f_ws}  # fmt: skip
    view = np.array([[f.get((a, b), 0.0) for b in names] for a in names])
    areas = tuple({"floor": disc, "roof": disc, "wall": side}[n] for n in names)
    return Enclosure(names, areas, view)


def test_a_round_chamber_against_coaxial_discs() -> None:
    """A round chamber under a flat roof (`KilnSpec` circle + flat): its floor sees its roof as
    two coaxial discs do, the wall the rest; its areas and volume the cylinder's."""
    kenzan = load_spec(DEFAULT_DESIGN2_DIR / "kenzan-muffle.yaml")
    flat_round = replace(kenzan, roofs=(replace(kenzan.roofs[0], form="flat"),))
    c = cavity_from_spec(flat_round)
    assert c.chamber.plan == "circle"
    assert c.chamber.diameter is not None
    r_, h = c.chamber.diameter / 2, c.chamber.height
    traced = rays.trace(list(c.zones), rays=N, volume=c.volume)
    a = dict(zip(traced.names, traced.areas, strict=True))
    assert a["floor"] == pytest.approx(math.pi * r_**2, rel=6e-3)
    assert a["wall"] == pytest.approx(2 * math.pi * r_ * h, rel=6e-3)
    assert c.volume == pytest.approx(math.pi * r_**2 * h, rel=6e-3)
    exact = _cylinder(traced.names, r_, h)
    assert np.abs(traced.view().view - exact.view).max() < 6e-3


def test_a_dome_over_a_round_chamber_against_the_covered_formula() -> None:
    """Breda's bottle kiln (`KilnSpec`): the dome a spherical cap of area π(a² + rise²) over the
    cylinder's top, its factors as `radiation.covered` gives them (Lienhard Exs. 10.1, 10.3)."""
    c = cavity_from_spec(load_spec(DEFAULT_DESIGN2_DIR / "breda-bottle.yaml"))
    assert c.chamber.diameter is not None
    r_, h, rise = c.chamber.diameter / 2, c.chamber.height, c.chamber.roof_rise
    cap = math.pi * (r_**2 + rise**2)
    traced = rays.trace(list(c.zones), rays=N, volume=c.volume)
    dome = float(traced.areas[traced.index("roof")])
    assert dome == pytest.approx(cap, rel=6e-3)
    exact = covered(_cylinder(traced.names, r_, h), "roof", dome)
    assert np.abs(traced.view().view - exact.view).max() < 6e-3


def test_an_open_top_is_its_own_face() -> None:
    c = cavity_from_spec(load_spec(DEFAULT_DESIGN2_DIR / "kenzan-muffle.yaml"))
    assert sorted(z.name for z in c.zones) == ["floor", "open top", "wall"]
    traced = rays.trace(list(c.zones), rays=10_000, volume=c.volume)
    a = dict(zip(traced.names, traced.areas, strict=True))
    assert a["open top"] == pytest.approx(a["floor"], rel=1e-3)


def test_a_source_with_every_ray_escaping() -> None:
    """In an open scene with gas zones, a face whose rays all escape adds nothing."""
    up = rays.Zone("up", np.array([[[0, 0, 0], [1, 0, 0], [1, 1, 0]],
                                   [[0, 0, 0], [1, 1, 0], [0, 1, 0]]], float))  # fmt: skip
    r = rays.trace([up], rays=200, closed=False, regions=HALVES, gas=("a", "b"), ks=(0.5,))
    assert r.lost == 200
    assert not r.tallies[0.5].gs1.any()


def test_the_closure_refuses_a_negative_exchange_area() -> None:
    x = np.array([[0.5, 0.5], [0.5, 0.5]])
    with pytest.raises(rays.GeometryError, match="negative"):
        rays.smooth(np.array([0.4, 1.0]), x, np.eye(2))


def test_a_triangle_with_no_area_is_refused() -> None:
    flat = rays.Zone("flat", np.zeros((1, 3, 3)))
    with pytest.raises(rays.GeometryError, match="no area"):
        rays.trace([flat], rays=10)


def test_an_opening_off_its_face_is_refused() -> None:
    z = _cube_zones()
    off = rays.Patch("hole", "floor", (0.45, 0.0, 0.0), (1, 0, 0), (0, 1, 0), (0.1, 0.1))
    with pytest.raises(rays.GeometryError, match="wholly on its face"):
        rays.trace(z, [off], rays=100)
    nowhere = rays.Patch("hole", "door", (0.0, 0.0, 0.0), (1, 0, 0), (0, 1, 0), (0.1, 0.1))
    with pytest.raises(rays.GeometryError, match="not a zone"):
        rays.trace(z, [nowhere], rays=100)


BIG = 10.0
HALVES = (
    rays.Region(0, (-BIG, -BIG, -BIG), (0.0, BIG, BIG)),
    rays.Region(1, (0.0, -BIG, -BIG), (BIG, BIG, BIG)),
)
KS = (0.3, 3.0)


@pytest.fixture(scope="module")
def halves() -> rays.Rays:
    """The unit cube as two gas zones, its left and right halves."""
    return rays.trace(_cube_zones(), rays=50_000, regions=HALVES, gas=("a", "b"), ks=KS)


def test_two_gas_zones_obey_hottels_summation_rules(halves: rays.Rays) -> None:
    """A surface's row, Σ_j s_i s_j + Σ_z g_z s_i = A_i, exact after the closure; a gas zone's,
    Σ_i g_z s_i + Σ_w g_z g_w = 4kV_z, within the noise; each half's volume from its own chords
    (Cauchy per zone); the zones' g s sum to the one-zone trace's."""
    assert halves.gas_volumes == pytest.approx([0.5, 0.5], rel=5e-3)
    for k in (0.0, *KS):
        ss, gs, gg = halves.exchange_zones(k)
        assert np.abs(ss.sum(axis=1) + gs.sum(axis=0) - halves.areas).max() < 1e-12
        assert np.abs(ss - ss.T).max() < 1e-14
        assert np.abs(gg - gg.T).max() < 1e-14
        rows = gs.sum(axis=1) + gg.sum(axis=1)
        assert rows == pytest.approx(4 * k * halves.gas_volumes, rel=2e-3, abs=1e-12)
        _, one = halves.exchange(k)
        assert np.abs(gs.sum(axis=0) - one).max() < 1e-3
    _, gs0, gg0 = halves.exchange_zones(0.0)
    assert not gs0.any()
    assert not gg0.any()
    # The left wall sees the gas of its own half far more than the other's
    left = halves.index("left")
    _, gs, _ = halves.exchange_zones(3.0)
    assert gs[0, left] > 3 * gs[1, left]


def test_gas_zones_tile_the_rays_path() -> None:
    zones = _cube_zones()
    gap = (rays.Region(0, (-BIG, -BIG, -BIG), (-0.1, BIG, BIG)), HALVES[1])
    with pytest.raises(rays.GeometryError, match="isn't covered"):
        rays.trace(zones, rays=200, regions=gap, gas=("a", "b"))
    overlap = (rays.Region(0, (-BIG, -BIG, -BIG), (0.1, BIG, BIG)), HALVES[1])
    with pytest.raises(rays.GeometryError, match="isn't covered"):
        rays.trace(zones, rays=200, regions=overlap, gas=("a", "b"))
    with pytest.raises(rays.GeometryError, match="need their regions"):
        rays.trace(zones, rays=200, gas=("a",))
    with pytest.raises(rays.GeometryError, match="need their regions"):
        rays.trace(zones, rays=200, regions=HALVES, gas=("a",))


def test_an_untraced_absorption_coefficient_is_refused(halves: rays.Rays) -> None:
    with pytest.raises(rays.GeometryError, match="wasn't traced"):
        halves.exchange_zones(1.0)


def test_a_spheres_halves_absorb_its_closed_form() -> None:
    """A sphere's two halves as gas zones: their g s sum to the one-zone closed form, 1 − 2[1 −
    (1 + a)e^(−a)]/a² of the wall's emission, a = kD; each half half of it by symmetry."""
    s: Any = trimesh.creation.icosphere(subdivisions=4, radius=0.5)
    wall = rays.Zone("wall", np.asarray(s.triangles)[:, [0, 2, 1]])
    kd = 1.0
    r = rays.trace([wall], rays=50_000, regions=HALVES, gas=("a", "b"), ks=(kd,))
    _, gs, _ = r.exchange_zones(kd)
    eps = 1 - 2 * (1 - (1 + kd) * math.exp(-kd)) / kd**2
    assert gs.sum() / r.areas[0] == pytest.approx(eps, abs=5e-3)
    assert gs[0, 0] == pytest.approx(gs[1, 0], rel=2e-2)


def test_an_opening_carved_from_a_face() -> None:
    """A 0.2 m square hole in the cube's floor: its own zone, the floor's area less it, and from
    the floor's middle it sees more of the roof than the floor does on average (0.19982)."""
    hole = rays.Patch("hole", "floor", (0.0, 0.0, 0.0), (1, 0, 0), (0, 1, 0), (0.1, 0.1))
    r = rays.trace(_cube_zones(), [hole], rays=N)
    a = dict(zip(r.names, r.areas, strict=True))
    assert a["floor"] == pytest.approx(1.0 - 0.04)
    assert a["hole"] == pytest.approx(0.04)
    f = r.view()
    assert f.factor("hole", "roof") > 0.21
    assert f.factor("floor", "roof") == pytest.approx(0.1998, abs=4e-3)
