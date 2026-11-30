"""Tests for Wave-3 ``v2/heat/stacked.py`` and ``core/tests/v2/band_cache.py``."""

from __future__ import annotations

import ast
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import band_cache
import numpy as np
import pytest

from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat.from_spec import Load, Wood
from kilndesigner.v2.heat.stacked import (
    VerticalSpread,
    stacked_model_from_spec,
    top_bottom_spread,
)
from kilndesigner.v2.spec import (
    Band,
    BurnersSpec,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    ElementsSpec,
    FireboxSpec,
    FiringSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OpeningSpec,
    RoofSpec,
    ShellSpec,
    SiteSpec,
    SpringingSpec,
    TargetSpec,
)

STACKED_PATH = (
    Path(__file__).resolve().parents[2] / "src" / "kilndesigner" / "v2" / "heat" / "stacked.py"
)


def _exact(v: float) -> Band:
    return Band(v, v, v)


def _lining(
    name: str,
    faces: tuple[str, ...],
    mat: str = "ifb-k23",
    thick: float = 0.1143,
    *,
    backing_by: str | None = None,
    z_from: Band | None = None,
    z_to: Band | None = None,
) -> LiningSpec:
    return LiningSpec(
        name=name,
        faces=faces,
        z_from=z_from or _exact(0.0),
        z_to=z_to or _exact(1.0),
        total_thickness=_exact(thick),
        layers=(
            LayerSpec(
                material=mat,
                library=mat,
                mix=None,
                thickness=_exact(thick),
                role=None,
                bonded=None,
            ),
        ),
        backing_by=backing_by,
        backing_part=None,
    )


def _make_chamber(
    name: str = "chamber",
    *,
    plan: str = "rectangle",
    length: float = 0.8,
    width: float = 0.8,
    height: float = 1.0,
    diameter: float | None = None,
    sides: int | None = None,
    roof_form: str = "flat",
    roof_rise: float | None = None,
    roof_spans: str | None = None,
    on_ground: bool = True,
    floor_below: tuple[str, ...] | None = None,
    wall_linings: tuple[LiningSpec, ...] | None = None,
    cover_share: float | None = None,
    cover_thickness: float | None = None,
) -> tuple[ChamberSpec, RoofSpec]:
    z_top = _exact(height) if roof_form in ("flat", "open") else None
    springings = (
        (SpringingSpec("left", "left", _exact(height)),) if roof_form in ("vault", "dome") else ()
    )
    fb = floor_below if floor_below is not None else (("ground",) if on_ground else ("air",))
    ch = ChamberSpec(
        name=name,
        plan=plan,
        length=_exact(length) if plan == "rectangle" else None,
        width=_exact(width) if plan == "rectangle" else None,
        diameter=_exact(diameter) if diameter is not None else None,
        sides=sides,
        x_from=_exact(0.0),
        x_centre=_exact(0.5 * length) if plan == "rectangle" else _exact(0.0),
        y_centre=_exact(0.0),
        z_floor=_exact(0.0),
        z_top=z_top,
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact(0.1143),
        floor_below=fb,
        walls=wall_linings if wall_linings is not None else (_lining("all", ("all",)),),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=_lining("floor", ("floor",)),
    )
    rf = RoofSpec(
        name="roof",
        over=(name,),
        form=roof_form,
        floor_of=None,
        profile="circular-segment" if roof_form == "vault" else None,
        spans=roof_spans,
        springings=springings,
        rise=_exact(roof_rise) if roof_rise is not None else None,
        z_crown=None,
        x_crown=None,
        cover_thickness=_exact(cover_thickness) if cover_thickness is not None else None,
        cover_share=_exact(cover_share) if cover_share is not None else None,
        linings=(_lining("roof", ("roof",)),),
        crosses=None,
    )
    return ch, rf


def _site() -> SiteSpec:
    return SiteSpec(
        ambient=_exact(294.15),
        coldest=None,
        elevation=None,
        wood_species=None,
        wood_moisture=None,
        wood_moisture_basis=None,
        wood_heating_value=None,
        wood_heating_value_basis=None,
        wood_library=None,
    )


def _firing(draft_kind: str, firing_time: float | None) -> FiringSpec:
    return FiringSpec(
        draft_kinds=(draft_kind,),
        atmosphere=None,
        time=_exact(firing_time) if firing_time is not None else None,
        time_is=None,
        targets=(
            TargetSpec(
                name="cone6",
                zone="chamber",
                cone=None,
                temperature=_exact(1493.15),
                is_end=True,
            ),
        ),
        stages=(),
        settings=(),
        fuel_uses=(),
    )


def _firebox(
    name: str = "fb",
    *,
    fires: tuple[str, ...] = (),
    role: str | None = None,
    lies: str | None = None,
) -> FireboxSpec:
    return FireboxSpec(
        name=name,
        fires=fires,
        role=role,
        lies=lies,
        within=None,
        shares=(),
        axis=None,
        stoking_faces=(),
        length=None,
        width=None,
        diameter=None,
        height=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=None,
        z_top=None,
        grate_z=None,
        grate_area=None,
        bar_thickness=None,
        walls=(),
    )


def _gas_spec(
    kid: str = "synth-stacked",
    *,
    plan: str = "rectangle",
    length: float = 0.8,
    width: float = 0.8,
    height: float = 1.0,
    diameter: float | None = None,
    sides: int | None = None,
    roof_form: str = "flat",
    roof_rise: float | None = None,
    roof_spans: str | None = None,
    draft_kind: str = "down",
    with_draft_path: bool = False,
    on_ground: bool = True,
    floor_below: tuple[str, ...] | None = None,
    wall_linings: tuple[LiningSpec, ...] | None = None,
    cover_share: float | None = None,
    cover_thickness: float | None = None,
    firing_time: float | None = 14_400.0,
    fireboxes: tuple[FireboxSpec, ...] = (),
) -> KilnSpec:
    ch, rf = _make_chamber(
        plan=plan,
        length=length,
        width=width,
        height=height,
        diameter=diameter,
        sides=sides,
        roof_form=roof_form,
        roof_rise=roof_rise,
        roof_spans=roof_spans,
        on_ground=on_ground,
        floor_below=floor_below,
        wall_linings=wall_linings,
        cover_share=cover_share,
        cover_thickness=cover_thickness,
    )
    openings: tuple[OpeningSpec, ...] = ()
    chimneys: tuple[ChimneySpec, ...] = ()
    if with_draft_path:
        openings = (
            OpeningSpec(
                name="inlet",
                role="burner-port",
                also=(),
                host="chamber",
                face="front",
                joins=(),
                shape="rectangle",
                width=_exact(0.12),
                height=_exact(0.12),
                length=None,
                diameter=None,
                area=None,
                total_area=None,
                count=_exact(2.0),
                x=None,
                y=None,
                z=None,
                z_point=None,
                z_foot=_exact(0.10),
                behaviour=None,
                closure=None,
                states=(),
            ),
            OpeningSpec(
                name="exit",
                role="exit-flue",
                also=(),
                host="chamber",
                face="back",
                joins=(),
                shape="rectangle",
                width=_exact(0.22),
                height=_exact(0.22),
                length=None,
                diameter=None,
                area=None,
                total_area=None,
                count=_exact(1.0),
                x=None,
                y=None,
                z=None,
                z_point=None,
                z_foot=_exact(0.05),
                behaviour=None,
                closure=None,
                states=(),
            ),
        )
        chimneys = (
            ChimneySpec(
                name="chimney",
                rises_from="chamber",
                stands_over=None,
                stands=None,
                profile=None,
                z_foot=None,
                z_top=None,
                height=_exact(4.5),
                sections=(
                    ChimneySectionSpec(
                        name="flue",
                        z=None,
                        shape="square",
                        width=_exact(0.25),
                        depth=_exact(0.25),
                        diameter=None,
                        area=None,
                        count=_exact(1.0),
                    ),
                ),
                walls=(),
            ),
        )
    return KilnSpec(
        id=kid,
        name=kid,
        mode="user",
        climb=None,
        chambers=(ch,),
        roofs=(rf,),
        walls=(),
        fireboxes=fireboxes,
        openings=openings,
        bag_walls=(),
        flues=(),
        chimneys=chimneys,
        dampers=(),
        restraints=(),
        fuels=(
            FuelSpec(
                name="propane",
                fuel_kind="propane",
                burns_in=(),
                moisture=None,
                heating_value=None,
                unit_mass=None,
                form="gas",
            ),
        ),
        burners=(
            BurnersSpec(
                name="main",
                fires="chamber",
                burner_type=None,
                count=_exact(2.0),
                rating=_exact(25_000.0),
                pressure=None,
                ports=(),
                fuel="propane",
                model=None,
            ),
        ),
        elements=(),
        oil_drips=(),
        firing=_firing(draft_kind, firing_time),
        missing=(),
        site=_site(),
        shells=(
            ShellSpec(name="shell", covers=("chamber", "roof"), finish="painted", casing=None),
        ),
    )


def _electric_spec(kid: str = "synth-electric") -> KilnSpec:
    ch, rf = _make_chamber(length=0.6, width=0.6, height=0.8, roof_form="flat", on_ground=False)
    return KilnSpec(
        id=kid,
        name=kid,
        mode="user",
        climb=None,
        chambers=(ch,),
        roofs=(rf,),
        walls=(),
        fireboxes=(),
        openings=(),
        bag_walls=(),
        flues=(),
        chimneys=(),
        dampers=(),
        restraints=(),
        fuels=(),
        burners=(),
        elements=(
            ElementsSpec(
                name="coils",
                surfaces=(("chamber", "left"), ("chamber", "right")),
                count=None,
                power=_exact(12_000.0),
                voltage=_exact(240.0),
                current=None,
                breaker=None,
                alloy="kanthal-a1",
            ),
        ),
        oil_drips=(),
        firing=_firing("none", None),
        missing=(),
        site=_site(),
        shells=(),
    )


def _std_load(height: float = 1.0) -> Load:
    return Load(
        mass=80.0,
        lo=(-0.25, -0.25, 0.05),
        hi=(0.25, 0.25, height - 0.10),
        emissivity=0.85,
        reference="synthetic stacked ware",
        gap=0.05,
    )


def test_stacked_has_zero_model_or_designfile_imports() -> None:
    tree = ast.parse(STACKED_PATH.read_text(encoding="utf-8"))
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if "kilndesigner.model" in alias.name or "designfile" in alias.name:
                    bad.append(alias.name)
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module
            and ("kilndesigner.model" in node.module or "designfile" in node.module)
        ):
            bad.append(node.module)
    assert bad == []


@pytest.mark.parametrize("levels", [2, 3])
@pytest.mark.parametrize("flow_direction", ["down", "up"])
def test_stacked_firing_stratification_and_energy_closure(levels: int, flow_direction: str) -> None:
    spec = _gas_spec(
        f"synth-{flow_direction}-{levels}",
        draft_kind=flow_direction,
        with_draft_path=(flow_direction == "down"),
    )
    model = stacked_model_from_spec(
        spec,
        _std_load(1.0),
        levels=levels,
        flow_direction=flow_direction,  # type: ignore[arg-type]
        n_rays=1_500,
        seed=20261110,
    )
    assert len(model.gas) == levels
    assert len(model.settings) == levels
    assert math.isclose(sum(s.mass for s in model.settings), 80.0, rel_tol=1e-12)
    if flow_direction == "up":
        assert model.gas[0].name == "tier 1 (bottom)"
        assert model.gas[-1].name == f"tier {levels} (top)"
        assert model.settings[0].zone == 0
        assert model.settings[-1].zone == levels - 1
    else:
        assert model.gas[0].name == f"tier {levels} (top)"
        assert model.gas[-1].name == "tier 1 (bottom)"
        assert model.settings[0].zone == levels - 1
        assert model.settings[-1].zone == 0

    firing = fi.fire(model, fi.FixedInput(0.0008), t_end=1_800.0, sample=300.0)
    assert firing.completed
    e = firing.energy
    closure = e["fuel heat"] - (e["flue"] + e["walls"] + e["setting"] + e["openings"])
    assert abs(closure) / e["fuel heat"] < 1e-5

    spread = top_bottom_spread(firing)
    assert isinstance(spread, VerticalSpread)
    assert spread.levels == levels
    assert spread.peak_delta_k >= abs(spread.delta_k) - 1e-12
    assert len(spread.steps) == 1

    # Hot combustion products enter zone 0 and cool sequentially along the gas stream
    assert firing.t_gases[-1, 0] > firing.t_gases[-1, -1]
    if flow_direction == "down":
        assert spread.delta_k > 1.0
        assert spread.t_top_k > spread.t_bottom_k
        if levels == 3:
            assert firing.t_settings[-1, 2] > firing.t_settings[-1, 1] > firing.t_settings[-1, 0]
    else:
        assert spread.delta_k < -1.0
        assert spread.t_bottom_k > spread.t_top_k
        if levels == 3:
            assert firing.t_settings[-1, 0] > firing.t_settings[-1, 1] > firing.t_settings[-1, 2]


def test_stacked_geometries_fuels_and_boundaries() -> None:
    # 1. Electric kiln (elements mapped onto split faces, wsgg forced transparent)
    el_model = stacked_model_from_spec(
        _electric_spec(),
        Load(40.0, (-0.2, -0.2, 0.05), (0.2, 0.2, 0.72), 0.85, "electric test"),
        levels=2,
        flow_direction="up",
        n_rays=1_000,
    )
    assert el_model.elements is not None
    assert len(el_model.elements.faces) == 4  # left 1, left 2, right 1, right 2
    el_fire = fi.fire(el_model, fi.MaxFire(), t_end=600.0, sample=300.0)
    assert el_fire.completed

    # 2. Rectangular vault (spans="across" and spans="along")
    for spans in ("across", "along"):
        v_spec = _gas_spec(
            f"vault-{spans}",
            height=1.0,
            roof_form="vault",
            roof_rise=0.15,
            roof_spans=spans,
        )
        v_model = stacked_model_from_spec(
            v_spec, _std_load(1.0), levels=2, flow_direction="down", n_rays=800
        )
        assert any(f.name == "roof" for f in v_model.faces)

    # 3. Rectangular open top (bare, partial shard lid, full shard lid)
    for cov in (None, 0.7, 1.0):
        o_spec = _gas_spec(
            f"open-{cov}",
            roof_form="open",
            cover_share=cov,
            cover_thickness=0.05 if cov is not None else None,
        )
        o_model = stacked_model_from_spec(
            o_spec, _std_load(1.0), levels=2, flow_direction="up", n_rays=800
        )
        if cov is None:
            assert any(op.name == "open top" for op in o_model.openings)
        elif cov < 1.0:
            assert any(op.name == "exhaust port" for op in o_model.openings)
            assert any(f.name == "shard cover" for f in o_model.faces)
        else:
            assert any(f.name == "shard cover" for f in o_model.faces)

    # 4. Cylinder & polygon (flat, dome, open, partial shard lid, full shard lid)
    cyl_dome = _gas_spec(
        "cyl-dome",
        plan="circle",
        diameter=0.9,
        height=1.0,
        roof_form="dome",
        roof_rise=0.15,
    )
    cd_model = stacked_model_from_spec(
        cyl_dome, _std_load(1.0), levels=2, flow_direction="down", n_rays=800
    )
    assert any(f.name == "wall 1" for f in cd_model.faces)
    assert any(f.name == "roof" for f in cd_model.faces)

    cyl_flat = _gas_spec(
        "cyl-flat",
        plan="circle",
        diameter=0.9,
        height=1.0,
        roof_form="flat",
        on_ground=False,
    )
    cf_model = stacked_model_from_spec(
        cyl_flat, _std_load(1.0), levels=2, flow_direction="up", n_rays=800
    )
    assert any(f.name == "roof" for f in cf_model.faces)
    assert next(f for f in cf_model.faces if f.name == "floor").wall.outside.kind == "air"

    for cov in (None, 0.6, 1.0):
        poly_open = _gas_spec(
            f"poly-{cov}",
            plan="polygon",
            diameter=0.9,
            sides=8,
            height=1.0,
            roof_form="open",
            cover_share=cov,
            cover_thickness=0.04 if cov is not None else None,
        )
        po_model = stacked_model_from_spec(
            poly_open, _std_load(1.0), levels=2, flow_direction="up", n_rays=800
        )
        assert len(po_model.settings) == 2

    # 5. Off-ground under-firebox floor + earth-backed walls (both partial z-span and full span)
    earth_partial = _lining(
        "all",
        ("all",),
        backing_by="earth",
        z_from=_exact(0.0),
        z_to=_exact(0.5),
    )
    e_spec = replace(
        _gas_spec(
            "earth-under",
            on_ground=False,
            floor_below=("firebox",),
            wall_linings=(earth_partial,),
            fireboxes=(_firebox("fb", role="under-floor", lies="under"),),
        ),
        fuels=(
            FuelSpec(
                name="wood",
                fuel_kind="wood",
                burns_in=("chamber",),
                moisture=None,
                heating_value=None,
                unit_mass=None,
                form="solid",
            ),
        ),
        burners=(),
    )
    e_model = stacked_model_from_spec(
        e_spec,
        _std_load(1.0),
        wood=Wood(0.15, 19.0e6, "test wood"),
        levels=2,
        flow_direction="up",
        n_rays=800,
    )
    floor_face = next(f for f in e_model.faces if f.name == "floor")
    assert floor_face.wall.outside.kind == "adiabatic"
    assert any(f.wall.outside.kind == "earth" for f in e_model.faces)

    earth_full = LiningSpec(
        name="all",
        faces=("all",),
        z_from=None,
        z_to=None,
        total_thickness=_exact(0.1143),
        layers=(LayerSpec("ifb-k23", "ifb-k23", None, _exact(0.1143), None, None),),
        backing_by="soil",
        backing_part=None,
    )
    ef_spec = _gas_spec("earth-full", on_ground=False, wall_linings=(earth_full,))
    ef_model = stacked_model_from_spec(
        ef_spec, _std_load(1.0), levels=2, flow_direction="down", n_rays=800
    )
    assert any(f.wall.outside.kind == "earth" for f in ef_model.faces)

    # Wood-fired spec
    wood_spec = replace(
        _gas_spec("wood-kiln"),
        fuels=(
            FuelSpec(
                name="wood",
                fuel_kind="wood",
                burns_in=("chamber",),
                moisture=None,
                heating_value=None,
                unit_mass=None,
                form="solid",
            ),
        ),
        burners=(),
        fireboxes=(_firebox("fb", fires=("chamber",)),),
    )
    w_model = stacked_model_from_spec(
        wood_spec,
        _std_load(1.0),
        wood=Wood(0.15, 19.0e6, "test wood"),
        levels=2,
        flow_direction="up",
        n_rays=800,
    )
    assert w_model.products.fuel.kind == "wood"


def test_stacked_refusals_and_spread_edge_cases() -> None:
    spec = _gas_spec()
    load = _std_load(1.0)

    with pytest.raises(NotModelledError, match="levels >= 2"):
        stacked_model_from_spec(spec, load, levels=1)

    with pytest.raises(NotModelledError, match="flow_direction"):
        stacked_model_from_spec(spec, load, levels=2, flow_direction="sideways")  # type: ignore[arg-type]

    with pytest.raises(NotModelledError, match="single-chamber"):
        stacked_model_from_spec(replace(spec, chambers=()), load, levels=2)
    ch2, _ = _make_chamber("c2")
    with pytest.raises(NotModelledError, match="single-chamber"):
        stacked_model_from_spec(replace(spec, chambers=(*spec.chambers, ch2)), load, levels=2)

    rect_dome = _gas_spec("rect-dome", roof_form="dome", roof_rise=0.2)
    with pytest.raises(NotModelledError, match="dome roof"):
        stacked_model_from_spec(rect_dome, load, levels=2)

    zero_h = _gas_spec("zero-h", height=0.0)
    with pytest.raises(NotModelledError, match="height must be > 0"):
        stacked_model_from_spec(zero_h, load, levels=2)

    tall_vault = _gas_spec(
        "tall-vault", height=0.5, roof_form="vault", roof_rise=0.6, roof_spans="across"
    )
    with pytest.raises(NotModelledError, match="cut through curved"):
        stacked_model_from_spec(tall_vault, _std_load(0.5), levels=3)

    with pytest.raises(NotModelledError, match="hi > lo"):
        stacked_model_from_spec(spec, Load(10.0, (0.0, 0.0, 0.1), (0.0, 0.2, 0.8), 0.8, "bad"))
    with pytest.raises(NotModelledError, match="lies outside chamber"):
        stacked_model_from_spec(spec, Load(10.0, (-0.5, -0.2, 0.1), (0.2, 0.2, 0.8), 0.8, "bad"))
    with pytest.raises(NotModelledError, match="does not reach all 2 tiers"):
        stacked_model_from_spec(spec, Load(10.0, (-0.2, -0.2, 0.05), (0.2, 0.2, 0.45), 0.8, "s"))

    earth_spec = _gas_spec(
        "earth-no-dur",
        wall_linings=(_lining("all", ("all",), backing_by="earth"),),
        firing_time=None,
    )
    with pytest.raises(NotModelledError, match="firing duration"):
        stacked_model_from_spec(earth_spec, load, levels=2)

    synthetic_flow_ordered = fi.Firing(
        times=np.array([0.0, 600.0]),
        t_gases=np.array([[300.0, 300.0], [1200.0, 1000.0]]),
        t_settings=np.array([[300.0, 300.0], [900.0, 750.0]]),
        fuel_rate=np.array([0.001, 0.001]),
        air_share=np.array([0.5, 0.5]),
        energy={
            "fuel kg": 0.6,
            "fuel heat": 1e6,
            "flue": 5e5,
            "walls": 3e5,
            "setting": 2e5,
            "openings": 0.0,
        },
        events={},
        completed=True,
        message="",
        gas=("tier 2 (top)", "tier 1 (bottom)"),
        main=0,
    )
    swapped = top_bottom_spread(synthetic_flow_ordered)
    assert swapped.t_top_k == pytest.approx(900.0)
    assert swapped.t_bottom_k == pytest.approx(750.0)
    assert swapped.delta_k == pytest.approx(150.0)

    single_tier = replace(synthetic_flow_ordered, t_settings=np.array([[300.0], [900.0]]))
    with pytest.raises(NotModelledError, match="at least 2"):
        top_bottom_spread(single_tier)


def test_band_cache_miss_hit_fingerprint_and_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fp1 = band_cache.engine_fingerprint()
    fp2 = band_cache.engine_fingerprint()
    assert fp1 == fp2
    assert len(fp1) == 64

    f_a = tmp_path / "a.py"
    f_b = tmp_path / "b.py"
    f_a.write_text("x = 1\n", encoding="utf-8")
    f_b.write_text("y = 2\n", encoding="utf-8")
    p_fp1 = band_cache.engine_fingerprint([f_b, f_a])
    f_a.write_text("x = 2\n", encoding="utf-8")
    p_fp2 = band_cache.engine_fingerprint([f_a, f_b])
    assert p_fp1 != p_fp2

    cache_dir = tmp_path / "cache"
    calls = 0

    def compute() -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return {
            "t_end_k": np.float64(1493.15),
            "steps": np.int64(42),
            "series": np.array([1.0, 2.0]),
        }

    res1 = band_cache.cached_band_result("corner/a:hi", compute, cache_dir=cache_dir)
    assert calls == 1
    assert res1["t_end_k"] == pytest.approx(1493.15)
    assert list(cache_dir.glob("*.json"))

    res2 = band_cache.cached_band_result("corner/a:hi", compute, cache_dir=cache_dir)
    assert calls == 1
    assert res2 == {"t_end_k": 1493.15, "steps": 42, "series": [1.0, 2.0]}

    res3 = band_cache.cached_band_result(
        "corner/a:hi", compute, cache_dir=cache_dir, fingerprint="deadbeef" * 8
    )
    assert calls == 2
    assert res3["steps"] == 42

    for p in cache_dir.glob("*.json"):
        p.write_text("{not-json", encoding="utf-8")
    band_cache.cached_band_result("corner/a:hi", compute, cache_dir=cache_dir)
    assert calls == 3

    calls = 0
    disabled_dir = tmp_path / "should_not_exist"
    out_off = band_cache.cached_band_result(
        "k", lambda: compute(), cache_dir=disabled_dir, enabled=False
    )
    out_off2 = band_cache.cached_band_result(
        "k", lambda: compute(), cache_dir=disabled_dir, enabled=False
    )
    assert calls == 2
    assert not disabled_dir.exists()
    assert out_off["steps"] == out_off2["steps"]

    monkeypatch.delenv(band_cache.ENV_VAR, raising=False)
    band_cache.cached_band_result("k", compute)
    assert calls == 3

    monkeypatch.setenv(band_cache.ENV_VAR, "0")
    band_cache.cached_band_result("k", compute)
    assert calls == 4

    env_cache = tmp_path / "env_cache"
    monkeypatch.setenv(band_cache.ENV_VAR, str(env_cache))
    band_cache.cached_band_result("env_key", compute)
    band_cache.cached_band_result("env_key", compute)
    assert calls == 5
    assert list(env_cache.glob("*.json"))

    with pytest.raises(TypeError, match="not JSON serializable"):
        band_cache.cached_band_result("bad", lambda: {"obj": object()}, cache_dir=cache_dir)
