"""Tests for V2-2 direct ``KilnSpec`` -> ``v2/heat`` adapter (``from_spec.py``)."""

from __future__ import annotations

import ast
import math
from dataclasses import replace
from pathlib import Path
from typing import Literal

import numpy as np
import pytest

from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat import from_spec as fs
from kilndesigner.v2.heat import gas, gasrad, rays
from kilndesigner.v2.heat import ground as gr
from kilndesigner.v2.heat import partial_lid as pl
from kilndesigner.v2.heat import series as se
from kilndesigner.v2.heat.from_spec import (
    HeatNotModelledError,
    Load,
    NotModelledError,
    OpeningTwoWayFlow,
    Wood,
    ambient_from_spec,
    cavity_from_spec,
    draft_inputs_from_spec,
    draft_path_from_spec,
    elements_from_spec,
    elevation_from_spec,
    firing_time_from_spec,
    fuel_from_spec,
    geometry_summary_from_spec,
    ground_from_spec,
    heat_model_from_spec,
    layer_from_spec,
    opening_two_way_flows,
    rated_fuel_from_spec,
    series_model_from_spec,
    shell_emissivity_from_spec,
    target_from_spec,
    wall_layers_from_spec,
)
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    BurnersSpec,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    ElementsSpec,
    FireboxSpec,
    FiringSpec,
    FloorStretchSpec,
    FlueSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    MemberSpec,
    OilDripSpec,
    OpeningSpec,
    OutlineSegmentSpec,
    RoofSpec,
    RoofStationSpec,
    ShellSpec,
    SiteSpec,
    SpringingSpec,
    TargetSpec,
    WallSpec,
    load_spec,
    reference_specs,
)

IN = 0.0254
FT = 0.3048
FROM_SPEC_PATH = (
    Path(__file__).resolve().parents[2] / "src" / "kilndesigner" / "v2" / "heat" / "from_spec.py"
)


def _exact(v: float) -> Band:
    return Band(v, v, v)


def _brick_lining(
    name: str, faces: tuple[str, ...], mat: str = "ifb-k23", thick: float = 0.1143
) -> LiningSpec:
    return LiningSpec(
        name=name,
        faces=faces,
        z_from=_exact(0.0),
        z_to=_exact(0.9),
        total_thickness=_exact(thick),
        layers=(
            LayerSpec(
                material=mat, library=mat, mix=None, thickness=_exact(thick), role=None, bonded=None
            ),
        ),
        backing_by=None,
        backing_part=None,
    )


def _base_box_spec(
    kid: str = "synth-box",
    *,
    length: float = 0.8,
    width: float = 0.8,
    height: float = 0.9,
    roof_form: str = "vault",
    roof_rise: float | None = 0.12,
    roof_spans: str | None = "across",
    on_ground: bool = True,
    mat: str = "ifb-k23",
    fuels: tuple[FuelSpec, ...] = (),
    burners: tuple[BurnersSpec, ...] = (),
    elements: tuple[ElementsSpec, ...] = (),
    fireboxes: tuple[FireboxSpec, ...] = (),
    oil_drips: tuple[OilDripSpec, ...] = (),
    openings: tuple[OpeningSpec, ...] = (),
    chimneys: tuple[ChimneySpec, ...] = (),
    shells: tuple[ShellSpec, ...] = (),
    site: SiteSpec | None = None,
    firing: FiringSpec | None = None,
    z_top: Band | None = None,
    springings: tuple[SpringingSpec, ...] = (),
    z_crown: Band | None = None,
    plan: str | None = "rectangle",
    diameter: Band | None = None,
    sides: int | None = None,
) -> KilnSpec:
    floor_lin = _brick_lining("floor", ("floor",), mat=mat)
    wall_lin = _brick_lining("all", ("all",), mat=mat)
    roof_lin = _brick_lining("roof", ("roof",), mat=mat)
    if not springings and roof_form in ("vault", "dome") and z_top is None and z_crown is None:
        springings = (SpringingSpec("left", "left", _exact(height)),)
    if z_top is None and roof_form in ("flat", "open"):
        z_top = _exact(height)
    ch = ChamberSpec(
        name="chamber",
        plan=plan,
        length=_exact(length) if plan == "rectangle" else None,
        width=_exact(width) if plan == "rectangle" else None,
        diameter=diameter,
        sides=sides,
        x_from=_exact(0.0),
        x_centre=_exact(0.5 * length) if plan == "rectangle" else _exact(0.0),
        y_centre=_exact(0.0),
        z_floor=_exact(0.0),
        z_top=z_top,
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact(0.1143),
        floor_below=("ground",) if on_ground else ("legs",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form=roof_form,
        floor_of=None,
        profile="circular-segment" if roof_form == "vault" else None,
        spans=roof_spans,
        springings=springings,
        rise=_exact(roof_rise) if roof_rise is not None else None,
        z_crown=z_crown,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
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
        fuels=fuels,
        burners=burners,
        elements=elements,
        oil_drips=oil_drips,
        firing=firing,
        missing=(),
        site=site,
        shells=shells,
    )


@pytest.fixture(scope="module")
def all_specs() -> dict[str, KilnSpec]:
    return reference_specs()


# --- 1. Zero model.py / designfile.py imports ----------------------------------------------------


def test_from_spec_has_zero_model_or_designfile_imports() -> None:
    tree = ast.parse(FROM_SPEC_PATH.read_text(encoding="utf-8"))
    forbidden = {
        "kilndesigner.model",
        "kilndesigner.designfile",
        "kilndesigner.v2.heat.kiln",
        "kilndesigner.v2.heat.chamber",
        "kilndesigner.v2.heat.draft_kiln",
        "kilndesigner.v2.heat.draft_kiln.kiln_path",
        "kilndesigner.v2.heat.paths",
    }
    imported: set[str] = set()
    used_kiln_path = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mod = node.module
            imported.add(mod)
            for alias in node.names:
                imported.add(f"{mod}.{alias.name}")
        elif (isinstance(node, ast.Attribute) and node.attr == "kiln_path") or (
            isinstance(node, ast.Name) and node.id == "kiln_path"
        ):
            used_kiln_path = True
    assert not (imported & forbidden), f"forbidden imports found: {imported & forbidden}"
    assert not used_kiln_path, "from_spec.py must never reference draft_kiln.kiln_path"
    assert issubclass(HeatNotModelledError, ValueError)
    assert NotModelledError is HeatNotModelledError


# --- 2. Full 52 reference_specs() sweep ----------------------------------------------------------


def test_sweep_all_52_reference_specs(all_specs: dict[str, KilnSpec]) -> None:
    assert len(all_specs) == 52
    counts: dict[str, dict[str, int]] = {
        fn_name: {"pass": 0, "not_modelled": 0}
        for fn_name in (
            "fuel",
            "target",
            "geometry",
            "cavity",
            "draft_inputs",
            "draft_path",
            "ground",
            "elements",
            "heat_model",
            "layers",
        )
    }

    empty_msgs: list[str] = []
    for kid, spec in all_specs.items():
        # Every builder must either succeed cleanly OR raise HeatNotModelledError (ValueError).
        for key, call in (
            ("fuel", lambda s=spec: fuel_from_spec(s)),
            ("target", lambda s=spec: target_from_spec(s)),
            ("geometry", lambda s=spec: geometry_summary_from_spec(s)),
            ("cavity", lambda s=spec: cavity_from_spec(s)),
            ("draft_inputs", lambda s=spec: draft_inputs_from_spec(s)),
            ("draft_path", lambda s=spec: draft_path_from_spec(s)),
            ("ground", lambda s=spec: ground_from_spec(s)),
            ("elements", lambda s=spec: elements_from_spec(s)),
        ):
            try:
                call()
                counts[key]["pass"] += 1
            except HeatNotModelledError as exc:
                if not str(exc):
                    empty_msgs.append(f"{kid}.{key}")
                counts[key]["not_modelled"] += 1

        # heat_model_from_spec with a small centred probe load
        probe = Load(10.0, (-0.05, -0.05, 0.05), (0.05, 0.05, 0.15), 0.9, "sweep probe")
        try:
            heat_model_from_spec(spec, probe, n_rays=500)
            counts["heat_model"]["pass"] += 1
        except HeatNotModelledError:
            counts["heat_model"]["not_modelled"] += 1

        # Wall/floor/roof linings sweep
        linings = (
            [w for ch in spec.chambers for w in ch.walls]
            + [ch.floor_lining for ch in spec.chambers if ch.floor_lining is not None]
            + [lin for rf in spec.roofs for lin in rf.linings]
        )
        for lin in linings:
            try:
                wall_layers_from_spec(lin)
                counts["layers"]["pass"] += 1
            except HeatNotModelledError:
                counts["layers"]["not_modelled"] += 1

    assert not empty_msgs, f"empty HeatNotModelledError messages: {empty_msgs}"
    print(f"52-kiln sweep counts: {counts}")
    for key in (
        "fuel",
        "target",
        "geometry",
        "cavity",
        "draft_inputs",
        "draft_path",
        "ground",
        "elements",
        "heat_model",
    ):
        assert counts[key]["pass"] + counts[key]["not_modelled"] == 52
    assert counts["geometry"]["pass"] > 20
    assert counts["target"]["pass"] >= 10
    assert counts["draft_inputs"]["pass"] > 30
    assert counts["draft_path"]["pass"] >= 11
    assert counts["ground"]["pass"] >= 5


# --- 3. Detailed tests on representative reference kilns ----------------------------------------


def test_fast_fire_representative() -> None:
    spec = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    with pytest.raises(HeatNotModelledError, match="wood moisture"):
        fuel_from_spec(spec)
    wood_fuel = fuel_from_spec(spec, Wood(0.12, 19.0e6, "FAO air-dried"))
    assert wood_fuel.kind == "wood"
    assert wood_fuel.moisture == pytest.approx(0.12)
    assert ambient_from_spec(spec) == pytest.approx(fs.DEFAULT_AMBIENT_K)
    assert elevation_from_spec(spec) is None
    assert target_from_spec(spec) == pytest.approx(1285.0 + 273.15, abs=0.5)
    assert firing_time_from_spec(spec) == pytest.approx(3.5 * 3600.0)

    geom = geometry_summary_from_spec(spec)
    assert geom.plan == "rectangle"
    assert geom.width == pytest.approx(36 * IN, rel=1e-3)
    assert geom.roof_form == "vault"
    assert geom.roof_rise > 0.0
    assert not geom.on_ground

    cav = cavity_from_spec(spec)
    traced = rays.trace(cav.zones, cav.patches, rays=2_000, seed=1, volume=cav.volume)
    assert traced.lost == 0
    assert abs(traced.volume - cav.volume) / cav.volume < 0.05

    draft = draft_inputs_from_spec(spec)
    assert "down" in draft.draft_kinds
    assert draft.pressure_pa == pytest.approx(gas.ATM)
    assert len(draft.chimneys) == 1
    assert draft.chimneys[0].height == pytest.approx(14 * FT, rel=1e-3)
    assert draft.chimneys[0].area == pytest.approx((9 * IN) ** 2, rel=1e-3)

    # Layer 0 of sides wall is ifb-k23 (succeeds); layer 1 is unprinted flexboard (fails honestly)
    sides = spec.chamber("chamber").walls[0]
    k23_layer = layer_from_spec(sides.layers[0])
    assert k23_layer.name == "ifb-k23"
    assert k23_layer.thickness == pytest.approx(4.5 * IN)
    with pytest.raises(HeatNotModelledError, match="thickness is missing"):
        wall_layers_from_spec(sides)


def test_olsen_kit_24_representative() -> None:
    spec = load_spec(DEFAULT_DESIGN2_DIR / "olsen-kit-24.yaml")
    with pytest.raises(HeatNotModelledError, match="gas fuel kind"):
        fuel_from_spec(spec)
    rf = rated_fuel_from_spec(spec, gas.propane())
    assert rf is not None
    assert rf > 0.0
    assert target_from_spec(spec) == pytest.approx(1285.0 + 273.15, abs=0.5)
    assert firing_time_from_spec(spec) == pytest.approx(8.0 * 3600.0)
    # Olsen 24's setter clearance z_from is a lower-bound-only band (least 2.5 in, hi=inf),
    # so springline.z is unbounded without variant:module and cavity_from_spec refuses honestly.
    with pytest.raises(HeatNotModelledError, match="unbounded"):
        cavity_from_spec(spec)
    draft = draft_inputs_from_spec(spec)
    assert "chimney" in draft.missing


def test_electric_car_45_representative() -> None:
    spec = load_spec(DEFAULT_DESIGN2_DIR / "electric-car-45.yaml")
    assert fuel_from_spec(spec) is gas.ELECTRIC
    assert rated_fuel_from_spec(spec, gas.ELECTRIC) is None
    with pytest.raises(HeatNotModelledError, match="alloy"):
        elements_from_spec(spec)
    with pytest.raises(HeatNotModelledError, match="roof form"):
        geometry_summary_from_spec(spec)
    with pytest.raises(HeatNotModelledError, match="target"):
        target_from_spec(spec)
    with pytest.raises(HeatNotModelledError, match="electric"):
        draft_inputs_from_spec(spec)


def test_singh_coal_representative() -> None:
    spec = load_spec(DEFAULT_DESIGN2_DIR / "singh-coal.yaml")
    with pytest.raises(HeatNotModelledError, match="coal"):
        fuel_from_spec(spec)
    coal = gas.solid(
        "Grade B coal", "coal", (0.72, 0.05, 0.12, 0.01, 0.01, 0.09), 0.05, 25e6, "test"
    )
    assert fuel_from_spec(spec, coal) is coal
    assert target_from_spec(spec) == pytest.approx(1285.0 + 273.15, abs=0.5)
    geom = geometry_summary_from_spec(spec)
    assert geom.plan == "circle"
    assert geom.diameter == pytest.approx(84 * IN, rel=1e-3)
    assert geom.roof_form == "dome"
    cav = cavity_from_spec(spec)
    traced = rays.trace(cav.zones, cav.patches, rays=2_000, seed=1, volume=cav.volume)
    assert traced.lost == 0


def test_kitade_tamba_anagama_hollyweird_and_church() -> None:
    kitade = load_spec(DEFAULT_DESIGN2_DIR / "kitade-tojilo.yaml")
    assert geometry_summary_from_spec(kitade, "chamber-1").plan == "rectangle"
    assert ground_from_spec(kitade, chamber_name="chamber-1").radius > 0.5
    with pytest.raises(HeatNotModelledError, match="single-chamber"):
        heat_model_from_spec(kitade, Load(20.0, (-0.1, -0.1, 0.1), (0.1, 0.1, 0.4), 0.9, "test"))

    tamba = load_spec(DEFAULT_DESIGN2_DIR / "tamba.yaml")
    with pytest.raises(HeatNotModelledError, match="length"):
        geometry_summary_from_spec(tamba, "seg-1")
    with pytest.raises(HeatNotModelledError, match="missing"):
        target_from_spec(tamba, "seg-1")

    anagama = load_spec(DEFAULT_DESIGN2_DIR / "anagama-hole.yaml")
    with pytest.raises(HeatNotModelledError):
        geometry_summary_from_spec(anagama)
    with pytest.raises(HeatNotModelledError):
        ground_from_spec(anagama)

    hollyweird = load_spec(DEFAULT_DESIGN2_DIR / "hollyweird.yaml")
    assert geometry_summary_from_spec(hollyweird, "chamber-1").roof_form == "dome"
    assert geometry_summary_from_spec(hollyweird, "chamber-2").roof_form == "dome"
    with pytest.raises(HeatNotModelledError, match="single-chamber"):
        heat_model_from_spec(
            hollyweird, Load(20.0, (-0.1, -0.1, 0.1), (0.1, 0.1, 0.4), 0.9, "test")
        )

    church = load_spec(DEFAULT_DESIGN2_DIR / "church-skaelskor.yaml")
    assert shell_emissivity_from_spec(church, "vault-anagama") == pytest.approx(0.95)
    assert shell_emissivity_from_spec(church) == pytest.approx(0.95)
    assert ground_from_spec(church).radius > 1.0
    church_geom = geometry_summary_from_spec(church)
    assert church_geom.roof_form == "crossing"
    assert church_geom.floor_area > 4.0
    assert church_geom.volume > 5.0
    assert church_geom.roof_rise > 0.0
    with pytest.raises(HeatNotModelledError, match="crossing"):
        cavity_from_spec(church)


# --- 4. Comprehensive unit & branch coverage tests on synthetic KilnSpecs ----------------------


def test_fuel_from_spec_all_variants_and_errors() -> None:
    # Hybrid electric + burners
    hybrid = _base_box_spec(
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"),),
                None,
                _exact(5000.0),
                _exact(240.0),
                None,
                None,
                "kanthal-a1",
            ),
        ),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", _exact(2.0), _exact(10000.0), None, (), "gas", None
            ),
        ),
    )
    with pytest.raises(HeatNotModelledError, match="hybrid"):
        fuel_from_spec(hybrid)

    # Burners + fireboxes
    both = _base_box_spec(
        burners=(BurnersSpec("b", "chamber", "venturi", _exact(2.0), None, None, (), "gas", None),),
        fireboxes=(
            FireboxSpec(
                "fb",
                ("chamber",),
                "main",
                "outside",
                None,
                (),
                "along",
                ("front",),
                _exact(0.4),
                _exact(0.4),
                None,
                _exact(0.4),
                None,
                None,
                None,
                _exact(0.0),
                _exact(0.4),
                None,
                None,
                None,
                (),
            ),
        ),
    )
    with pytest.raises(HeatNotModelledError, match="one kind of heat"):
        fuel_from_spec(both)

    # Gas propane & natural-gas & unsupported gas
    for kind, expected_name in (("propane", "propane"), ("natural-gas", "natural gas (methane)")):
        sp = _base_box_spec(
            fuels=(FuelSpec("g", kind, ("chamber",), None, None, None, None),),
            burners=(
                BurnersSpec(
                    "b", "chamber", "venturi", _exact(4.0), _exact(15000.0), None, (), "g", None
                ),
            ),
        )
        f = fuel_from_spec(sp)
        assert f.name == expected_name
        assert rated_fuel_from_spec(sp, f) == pytest.approx(60000.0 / f.hhv)

    bad_gas = _base_box_spec(
        fuels=(FuelSpec("g", "butane", ("chamber",), None, None, None, None),),
        burners=(BurnersSpec("b", "chamber", "venturi", _exact(4.0), None, None, (), "g", None),),
    )
    with pytest.raises(HeatNotModelledError, match="butane"):
        fuel_from_spec(bad_gas)
    assert rated_fuel_from_spec(bad_gas, gas.propane()) is None

    # No fuels, empty vs oil drip
    with pytest.raises(HeatNotModelledError, match="no fuel"):
        fuel_from_spec(_base_box_spec())
    from kilndesigner.v2.spec import OilDripSpec

    drip_sp = _base_box_spec(
        oil_drips=(OilDripSpec("d", "chamber", None, None, _exact(3.0), None),)
    )
    with pytest.raises(HeatNotModelledError, match="oil"):
        fuel_from_spec(drip_sp)
    oil_f = gas.solid("diesel", "oil", (0.86, 0.13, 0.007, 0.0, 0.003, 0.0), 0.0, 42.5e6, "test")
    assert fuel_from_spec(drip_sp, oil_f) is oil_f

    # Multiple fuels & mismatched override & None fuel_kind
    multi = _base_box_spec(
        fuels=(
            FuelSpec("w", "wood", ("chamber",), None, None, None, None),
            FuelSpec("o", "oil", ("chamber",), None, None, None, None),
        )
    )
    with pytest.raises(HeatNotModelledError, match="multiple fuel kinds"):
        fuel_from_spec(multi)
    with pytest.raises(HeatNotModelledError, match="spec burns"):
        fuel_from_spec(multi, gas.propane())
    assert fuel_from_spec(multi, oil_f) is oil_f
    with pytest.raises(HeatNotModelledError, match="fuel kind is not given"):
        fuel_from_spec(
            _base_box_spec(fuels=(FuelSpec("u", None, ("chamber",), None, None, None, None),))
        )

    # Wood via FuelSpec direct, FuelSpec with composition, FuelSpec gross error, library, SiteSpec
    w_direct = _base_box_spec(
        fuels=(FuelSpec("w", "wood", ("chamber",), _exact(0.15), _exact(19e6), None, None),)
    )
    assert fuel_from_spec(w_direct).moisture == pytest.approx(0.15)

    w_comp = _base_box_spec(
        fuels=(
            FuelSpec(
                "w",
                "wood",
                ("chamber",),
                _exact(0.12),
                _exact(19e6),
                None,
                None,
                composition=(
                    ("C", _exact(0.50)),
                    ("H", _exact(0.06)),
                    ("O", _exact(0.44)),
                    ("N", _exact(0.0)),
                    ("S", _exact(0.0)),
                    ("ash", _exact(0.0)),
                ),
            ),
        )
    )
    assert fuel_from_spec(w_comp).net_dry == pytest.approx(19e6)

    w_gross = _base_box_spec(
        fuels=(
            FuelSpec(
                "w",
                "wood",
                ("chamber",),
                _exact(0.12),
                _exact(20e6),
                None,
                None,
                heating_value_basis="gross",
            ),
        )
    )
    with pytest.raises(HeatNotModelledError, match="gross heating value"):
        fuel_from_spec(w_gross)

    w_lib = _base_box_spec(
        fuels=(FuelSpec("w", "wood", ("chamber",), None, None, None, None, library="pine"),)
    )
    with pytest.raises(HeatNotModelledError, match="wood library"):
        fuel_from_spec(w_lib)

    w_site = _base_box_spec(
        fuels=(FuelSpec("w", "wood", ("chamber",), None, None, None, None),),
        site=SiteSpec(
            _exact(295.0), None, None, "pine", _exact(0.14), "wet", _exact(18.8e6), "net", None
        ),
    )
    assert fuel_from_spec(w_site).moisture == pytest.approx(0.14)

    w_site_gross = _base_box_spec(
        fuels=(FuelSpec("w", "wood", ("chamber",), None, None, None, None),),
        site=SiteSpec(None, None, None, "pine", _exact(0.14), "wet", _exact(20e6), "gross", None),
    )
    with pytest.raises(HeatNotModelledError, match="gross heating value"):
        fuel_from_spec(w_site_gross)


def test_layers_shells_targets_and_bands() -> None:
    # Unbounded band via public ambient_from_spec
    unbounded = _base_box_spec(
        site=SiteSpec(Band(1.0, math.inf), None, None, None, None, None, None, None, None)
    )
    with pytest.raises(HeatNotModelledError, match="unbounded"):
        ambient_from_spec(unbounded)

    # Layer errors
    with pytest.raises(HeatNotModelledError, match="no material"):
        layer_from_spec(LayerSpec("", None, None, _exact(0.1), None, None))
    with pytest.raises(HeatNotModelledError, match="thickness is missing"):
        layer_from_spec(LayerSpec("ifb-k23", "ifb-k23", None, None, None, None))
    with pytest.raises(HeatNotModelledError, match="must be > 0"):
        layer_from_spec(LayerSpec("ifb-k23", "ifb-k23", None, _exact(0.0), None, None))
    with pytest.raises(HeatNotModelledError, match="unknown material"):
        layer_from_spec(LayerSpec("unobtainium", None, None, _exact(0.1), None, None))
    with pytest.raises(HeatNotModelledError, match="no layers"):
        wall_layers_from_spec(LiningSpec("empty", ("all",), None, None, None, (), None, None))

    # Dense brick low-T fired clay cp extension & castable cp class fallback
    dense = layer_from_spec(
        LayerSpec("dense", "firebrick-medium-duty-smithfield", None, _exact(0.114), None, None)
    )
    assert float(dense.heat_capacity.cp(np.array([24.0 + 273.15]))[0]) == pytest.approx(800.0)
    cast = layer_from_spec(
        LayerSpec("cast", "kast-o-lite-26-li-plus", None, _exact(0.1), None, None)
    )
    assert cast.name == "kast-o-lite-26-li-plus"

    # Shell emissivity variants
    sp_shells = _base_box_spec(
        shells=(
            ShellSpec("s1", ("chamber",), "oxidised-steel", None),
            ShellSpec("s2", ("roof",), "rolled-steel-sheet", None),
            ShellSpec("s3", ("chimney",), "bare-brick", None),
            ShellSpec("s4", ("none",), None, None),
            ShellSpec("s5", ("bad",), "chrome-mirror", None),
        )
    )
    assert shell_emissivity_from_spec(sp_shells, "chamber") == pytest.approx(0.79)
    assert shell_emissivity_from_spec(sp_shells, "roof") == pytest.approx(0.6)
    assert shell_emissivity_from_spec(sp_shells, "chimney") == pytest.approx(0.95)
    assert shell_emissivity_from_spec(sp_shells, "none") == pytest.approx(0.79)
    assert shell_emissivity_from_spec(sp_shells, "unlisted") == pytest.approx(0.79)
    with pytest.raises(HeatNotModelledError, match="unsupported shell finish"):
        shell_emissivity_from_spec(sp_shells, "bad")

    # Targets & firing times
    sp_t = _base_box_spec(
        firing=FiringSpec(
            ("down",),
            None,
            None,
            None,
            (TargetSpec("t", "other", "99", None, True),),
            (),
            (),
            (),
            _exact(18000.0),
        )
    )
    assert firing_time_from_spec(sp_t) == pytest.approx(18000.0)
    assert firing_time_from_spec(_base_box_spec()) is None
    with pytest.raises(HeatNotModelledError, match="not in the Orton table"):
        target_from_spec(sp_t)


def test_elements_from_spec_power_modes_and_errors() -> None:
    firing = FiringSpec(
        ("none",), None, None, None, (TargetSpec("top", "chamber", "8", None, True),), (), (), ()
    )
    sp_brk = _base_box_spec(
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"), ("chamber", "right")),
                None,
                None,
                _exact(240.0),
                None,
                _exact(50.0),
                "kanthal-a1",
            ),
        ),
        firing=firing,
    )
    el_brk = elements_from_spec(sp_brk, phases=3)
    assert el_brk is not None
    assert el_brk.power == pytest.approx(3**0.5 * 240.0 * 0.8 * 50.0)

    sp_cur = replace(
        sp_brk,
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"),),
                None,
                None,
                _exact(240.0),
                _exact(40.0),
                None,
                "kanthal-a1",
            ),
        ),
    )
    el_cur = elements_from_spec(sp_cur)
    assert el_cur is not None
    assert el_cur.power == pytest.approx(240.0 * 40.0)

    sp_pow = replace(
        sp_brk,
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"),),
                None,
                _exact(9600.0),
                _exact(240.0),
                None,
                None,
                "kanthal-a1",
            ),
        ),
    )
    el_pow = elements_from_spec(sp_pow, wire=(0.003, 10.0, 4))
    assert el_pow is not None
    assert el_pow.surface_load is not None

    with pytest.raises(HeatNotModelledError, match="no elements on chamber"):
        elements_from_spec(sp_pow, chamber_name="other")
    with pytest.raises(HeatNotModelledError, match="surfaces/walls"):
        elements_from_spec(
            replace(
                sp_pow,
                elements=(
                    ElementsSpec(
                        "el", (), None, _exact(9600.0), _exact(240.0), None, None, "kanthal-a1"
                    ),
                ),
            )
        )
    with pytest.raises(HeatNotModelledError, match="unknown alloy"):
        elements_from_spec(
            replace(
                sp_pow,
                elements=(
                    ElementsSpec(
                        "el",
                        (("chamber", "left"),),
                        None,
                        _exact(9600.0),
                        _exact(240.0),
                        None,
                        None,
                        "no-alloy",
                    ),
                ),
            )
        )
    with pytest.raises(HeatNotModelledError, match="voltage"):
        elements_from_spec(
            replace(
                sp_pow,
                elements=(
                    ElementsSpec(
                        "el",
                        (("chamber", "left"),),
                        None,
                        _exact(9600.0),
                        None,
                        None,
                        None,
                        "kanthal-a1",
                    ),
                ),
            )
        )
    with pytest.raises(HeatNotModelledError, match="power, current, and breaker"):
        elements_from_spec(
            replace(
                sp_pow,
                elements=(
                    ElementsSpec(
                        "el",
                        (("chamber", "left"),),
                        None,
                        None,
                        _exact(240.0),
                        None,
                        None,
                        "kanthal-a1",
                    ),
                ),
            )
        )


def test_geometry_cavity_draft_and_ground_variants() -> None:
    # Polygon electric open-top & domed cylinder
    firing_el = FiringSpec(
        ("none",),
        None,
        None,
        None,
        (TargetSpec("top", "chamber", None, _exact(1473.15), True),),
        (),
        (),
        (),
    )
    poly = _base_box_spec(
        plan="polygon",
        diameter=_exact(0.7),
        sides=12,
        height=0.7,
        roof_form="open",
        roof_rise=None,
        on_ground=True,
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "wall"),),
                None,
                _exact(11520.0),
                _exact(240.0),
                None,
                None,
                "kanthal-a1",
            ),
        ),
        firing=firing_el,
    )
    g_poly = ground_from_spec(poly)
    assert g_poly.radius > 0.3
    cav_poly = cavity_from_spec(poly)
    assert "open top" in cav_poly.face_names
    assert (
        rays.trace(
            cav_poly.zones, cav_poly.patches, rays=1_000, seed=2, volume=cav_poly.volume
        ).lost
        == 0
    )

    # Tall parabolic arch along + openings with patches on front/back/left/right
    ops = (
        OpeningSpec(
            "door",
            "door",
            (),
            "chamber",
            "front",
            ("outside", "chamber"),
            "rectangle",
            _exact(0.3),
            _exact(0.4),
            None,
            None,
            None,
            None,
            _exact(1.0),
            None,
            _exact(0.0),
            None,
            "foot",
            _exact(0.1),
            None,
            None,
            (),
        ),
        OpeningSpec(
            "exit",
            "exit-flue",
            (),
            "chamber",
            "back",
            ("chamber", "chimney"),
            "rectangle",
            _exact(0.2),
            _exact(0.2),
            None,
            None,
            None,
            None,
            _exact(1.0),
            None,
            _exact(0.0),
            None,
            "foot",
            _exact(0.1),
            None,
            None,
            (),
        ),
        OpeningSpec(
            "port",
            "burner-port",
            (),
            "chamber",
            "left",
            ("outside", "chamber"),
            "circle",
            None,
            None,
            None,
            _exact(0.1),
            None,
            None,
            _exact(1.0),
            _exact(0.4),
            None,
            None,
            "foot",
            _exact(0.2),
            None,
            None,
            (),
        ),
        OpeningSpec(
            "spy",
            "spy-hole",
            (),
            "chamber",
            "right",
            ("outside", "chamber"),
            "rectangle",
            _exact(0.05),
            _exact(0.05),
            None,
            None,
            None,
            None,
            _exact(1.0),
            _exact(0.4),
            None,
            None,
            "foot",
            _exact(0.3),
            None,
            None,
            (),
        ),
        OpeningSpec(
            "big",
            "door",
            (),
            "chamber",
            "front",
            ("outside", "chamber"),
            "rectangle",
            _exact(5.0),
            _exact(5.0),
            None,
            None,
            None,
            None,
            _exact(1.0),
            None,
            _exact(0.0),
            None,
            "foot",
            _exact(0.0),
            None,
            None,
            (),
        ),
        OpeningSpec(
            "multi",
            "air-inlet",
            (),
            "chamber",
            "front",
            ("outside", "chamber"),
            "rectangle",
            None,
            None,
            None,
            None,
            None,
            _exact(0.04),
            _exact(2.0),
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            (),
        ),
    )
    tall_arch = _base_box_spec(
        length=1.0,
        width=0.8,
        height=0.6,
        roof_form="vault",
        roof_rise=0.7,  # > 0.5 * span -> parabolic branch
        roof_spans="along",
        openings=ops,
        chimneys=(
            ChimneySpec(
                "cm1",
                "chamber",
                None,
                "beside",
                None,
                _exact(0.0),
                _exact(4.0),
                _exact(4.0),
                (
                    ChimneySectionSpec(
                        "foot", _exact(0.0), "circle", None, None, _exact(0.25), None, None
                    ),
                ),
                (),
            ),
            ChimneySpec("cm2", "chamber", None, "beside", None, None, None, None, (), ()),
        ),
        site=SiteSpec(_exact(295.0), None, _exact(1500.0), None, None, None, None, None, None),
        firing=FiringSpec(
            ("cross",),
            None,
            None,
            None,
            (TargetSpec("top", "chamber", "10", None, True),),
            (),
            (),
            (),
        ),
    )
    cav_arch = cavity_from_spec(tall_arch)
    assert (
        len(cav_arch.patches) == 3
    )  # door, exit, spy (port lacks w/h, big out of bounds, multi count=2)
    assert "big" in cav_arch.unplaced_openings
    assert (
        rays.trace(
            cav_arch.zones, cav_arch.patches, rays=1_000, seed=3, volume=cav_arch.volume
        ).lost
        == 0
    )
    di = draft_inputs_from_spec(tall_arch)
    assert di.pressure_pa < gas.ATM
    assert "cm2.height" in di.missing

    # Errors: missing chamber/roof/height/rise, dome on rectangle
    with pytest.raises(HeatNotModelledError, match="no chambers"):
        geometry_summary_from_spec(replace(poly, chambers=()))
    with pytest.raises(HeatNotModelledError, match="no chamber named"):
        geometry_summary_from_spec(poly, "missing")
    with pytest.raises(HeatNotModelledError, match="no roof"):
        geometry_summary_from_spec(replace(poly, roofs=()))
    with pytest.raises(HeatNotModelledError, match="not on ground"):
        ground_from_spec(_base_box_spec(on_ground=False))
    with pytest.raises(HeatNotModelledError, match="not given"):
        ground_from_spec(replace(poly, chambers=(replace(poly.chambers[0], floor_below=()),)))
    with pytest.raises(HeatNotModelledError, match="rectangular chamber with dome"):
        cavity_from_spec(_base_box_spec(roof_form="dome", roof_rise=0.2))


def test_heat_model_from_spec_and_short_firing() -> None:
    # 1. Electric box kiln -> builds ZoneModel and integrates cleanly with firing.fire
    firing_el = FiringSpec(
        ("none",), None, None, None, (TargetSpec("top", "chamber", "6", None, True),), (), (), ()
    )
    el_spec = _base_box_spec(
        length=0.6,
        width=0.6,
        height=0.6,
        roof_form="flat",
        roof_rise=None,
        on_ground=False,
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"), ("chamber", "right")),
                None,
                _exact(8000.0),
                _exact(240.0),
                None,
                None,
                "kanthal-a1",
            ),
        ),
        firing=firing_el,
    )
    load = Load(8.0, (-0.15, -0.15, 0.05), (0.15, 0.15, 0.35), 0.9, "synthetic test load")
    m_el = heat_model_from_spec(el_spec, load, n_rays=2_000, seed=42)
    assert m_el.elements is not None
    assert m_el.products.fuel is gas.ELECTRIC
    res = fi.fire(m_el, fi.MaxFire(), 600.0, (), sample=300.0)
    assert res.completed
    assert res.t_setting[-1] > m_el.t_room

    # 2. Propane cross-draft vaulted kiln with ground, openings, and dorigon2013
    gas_spec = _base_box_spec(
        length=0.8,
        width=0.8,
        height=0.7,
        roof_form="vault",
        roof_rise=0.12,
        on_ground=True,
        mat="firebrick-medium-duty-smithfield",
        fuels=(FuelSpec("p", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", _exact(4.0), _exact(15000.0), None, (), "p", None
            ),
        ),
        openings=(
            OpeningSpec(
                "inlet",
                "burner-port",
                (),
                "chamber",
                "front",
                ("outside", "chamber"),
                "rectangle",
                _exact(0.1),
                _exact(0.1),
                None,
                None,
                None,
                None,
                _exact(1.0),
                None,
                _exact(0.0),
                None,
                "foot",
                _exact(0.1),
                None,
                None,
                (),
            ),
            OpeningSpec(
                "flue",
                "exit-flue",
                (),
                "chamber",
                "back",
                ("chamber", "chimney"),
                "rectangle",
                _exact(0.15),
                _exact(0.15),
                None,
                None,
                None,
                None,
                _exact(1.0),
                None,
                _exact(0.0),
                None,
                "foot",
                _exact(0.1),
                None,
                None,
                (),
            ),
        ),
        firing=FiringSpec(
            ("cross",),
            None,
            None,
            None,
            (TargetSpec("top", "chamber", "10", None, True),),
            (),
            (),
            (),
        ),
    )
    m_gas = heat_model_from_spec(
        gas_spec, load, air_ratio=1.1, wsgg="dorigon2013", n_rays=2_000, seed=43
    )
    assert m_gas.ground is not None
    assert any(o.kind == "flame" for o in m_gas.openings)
    assert any(o.kind == "flue" for o in m_gas.openings)

    # 3. Round domed kiln with under-floor firebox -> adiabatic floor, transparent wsgg
    dome_spec = _base_box_spec(
        plan="circle",
        diameter=_exact(0.9),
        height=0.7,
        roof_form="dome",
        roof_rise=0.25,
        on_ground=False,
        fuels=(FuelSpec("ng", "natural-gas", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", _exact(4.0), _exact(15000.0), None, (), "ng", None
            ),
        ),
        fireboxes=(
            FireboxSpec(
                "fb",
                ("chamber",),
                "main",
                "under",
                None,
                (),
                "along",
                ("front",),
                _exact(0.4),
                _exact(0.4),
                None,
                _exact(0.3),
                None,
                None,
                None,
                _exact(-0.3),
                _exact(0.0),
                None,
                None,
                None,
                (),
            ),
        ),
    )
    # Burners + fireboxes together are refused by fuel_from_spec; test pure wood + under-firebox.
    dome_wood = replace(
        dome_spec,
        burners=(),
        fuels=(FuelSpec("w", "wood", ("chamber",), _exact(0.15), _exact(19e6), None, None),),
    )
    m_dome = heat_model_from_spec(dome_wood, load, wsgg="transparent", n_rays=1_500, seed=44)
    floor_face = next(f for f in m_dome.faces if f.name == "floor")
    assert floor_face.wall.outside.kind == "adiabatic"

    # 4. Load outside chamber -> HeatNotModelledError
    bad_load = Load(10.0, (-1.0, -0.1, 0.05), (0.1, 0.1, 0.2), 0.9, "too wide")
    with pytest.raises(HeatNotModelledError, match="outside chamber"):
        heat_model_from_spec(el_spec, bad_load, n_rays=500)
    with pytest.raises(HeatNotModelledError, match="hi > lo"):
        heat_model_from_spec(
            el_spec, Load(10.0, (0.1, 0.1, 0.1), (-0.1, 0.2, 0.2), 0.9, "bad"), n_rays=500
        )


def test_coverage_edge_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    from typing import Any

    from kilndesigner.library import material as lib_material

    # Solid coal spec -> gas.solid + gross/missing-CHO/bad-kind fallbacks via fuel_from_spec
    coal_spec = _base_box_spec(
        fuels=(
            FuelSpec(
                "bituminous",
                "coal",
                ("chamber",),
                _exact(0.04),
                _exact(28e6),
                None,
                None,
                heating_value_basis="net",
                composition=(
                    ("C", _exact(0.76)),
                    ("H", _exact(0.05)),
                    ("O", _exact(0.10)),
                    ("N", _exact(0.02)),
                    ("S", _exact(0.01)),
                    ("ash", _exact(0.06)),
                ),
            ),
        ),
    )
    solid_fuel = fuel_from_spec(coal_spec)
    assert solid_fuel.kind == "coal"
    for bad_fuel in (
        replace(coal_spec.fuels[0], heating_value_basis="gross"),
        replace(coal_spec.fuels[0], composition=(("C", _exact(0.8)),)),
        replace(coal_spec.fuels[0], fuel_kind="lpg"),
    ):
        with pytest.raises(HeatNotModelledError):
            fuel_from_spec(replace(coal_spec, fuels=(bad_fuel,)))

    # firing_time_from_spec -> None when firing has no time/target_time; target with explicit K
    assert (
        firing_time_from_spec(
            replace(
                coal_spec,
                firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
            )
        )
        is None
    )
    assert target_from_spec(
        replace(
            coal_spec,
            firing=FiringSpec(
                ("up",),
                None,
                None,
                None,
                (TargetSpec("top", "chamber", None, _exact(1500.0), True),),
                (),
                (),
                (),
            ),
        )
    ) == pytest.approx(1500.0)

    # Layer without specific_heat and heat_model_from_spec with non-ceramic hot-face emissivity
    fake_mat = lib_material("ifb-k23").model_copy(update={"specific_heat": None})

    def _no_cp(_mid: str) -> Any:
        return fake_mat

    monkeypatch.setattr(fs, "material", _no_cp)
    with pytest.raises(HeatNotModelledError, match="no specific heat"):
        layer_from_spec(LayerSpec("ifb-k23", "ifb-k23", None, _exact(0.1), None, None))
    monkeypatch.undo()

    no_eps_mat = lib_material("ifb-k23").model_copy(update={"kind": "steel"})

    def _no_eps(_mid: str) -> Any:
        return no_eps_mat

    monkeypatch.setattr(fs, "material", _no_eps)
    steel_lined = _base_box_spec(
        fuels=(FuelSpec("w", "wood", ("chamber",), _exact(0.15), _exact(19e6), None, None),),
    )
    load = Load(15.0, (-0.1, -0.1, 0.05), (0.1, 0.1, 0.2), 0.9, "probe")
    with pytest.raises(HeatNotModelledError, match="hot-face emissivity"):
        heat_model_from_spec(steel_lined, load, n_rays=500)
    monkeypatch.undo()

    # Crossing roof + _wall_and_rise edge branches
    crossing = replace(
        coal_spec,
        roofs=(replace(coal_spec.roofs[0], crosses=("a", "b")),),
    )
    with pytest.raises(HeatNotModelledError, match="crossing roof"):
        cavity_from_spec(crossing)

    catenary = replace(coal_spec, roofs=(replace(coal_spec.roofs[0], form="catenary"),))
    with pytest.raises(HeatNotModelledError, match="unsupported roof form"):
        geometry_summary_from_spec(catenary)

    no_z_floor = replace(coal_spec, chambers=(replace(coal_spec.chambers[0], z_floor=None),))
    with pytest.raises(HeatNotModelledError, match="floor datum"):
        geometry_summary_from_spec(no_z_floor)

    # Vault with z_top, walls[0].z_to, z_crown-only, rise-missing, and zero-rise degenerate vault
    vault_base = _base_box_spec(roof_form="vault", roof_rise=0.2)
    with_z_top = replace(
        vault_base,
        chambers=(replace(vault_base.chambers[0], z_top=_exact(0.6)),),
        roofs=(replace(vault_base.roofs[0], springings=()),),
    )
    assert geometry_summary_from_spec(with_z_top).height == pytest.approx(0.6)

    with_wall_z_to = replace(
        vault_base,
        chambers=(
            replace(
                vault_base.chambers[0],
                walls=(replace(vault_base.chambers[0].walls[0], z_to=_exact(0.6)),),
            ),
        ),
        roofs=(replace(vault_base.roofs[0], springings=()),),
    )
    assert geometry_summary_from_spec(with_wall_z_to).height == pytest.approx(0.6)

    with_crown_no_wall = replace(
        vault_base,
        chambers=(replace(vault_base.chambers[0], walls=()),),
        roofs=(replace(vault_base.roofs[0], springings=(), z_crown=_exact(0.8)),),
    )
    assert geometry_summary_from_spec(with_crown_no_wall).height == pytest.approx(0.6)

    no_wall_no_crown = replace(
        with_crown_no_wall, roofs=(replace(with_crown_no_wall.roofs[0], z_crown=None),)
    )
    with pytest.raises(HeatNotModelledError, match="springline"):
        geometry_summary_from_spec(no_wall_no_crown)

    rise_from_crown = replace(
        vault_base,
        roofs=(replace(vault_base.roofs[0], rise=None, z_crown=_exact(1.0)),),
    )
    assert geometry_summary_from_spec(rise_from_crown).roof_rise == pytest.approx(0.1)

    missing_rise = replace(
        vault_base,
        roofs=(replace(vault_base.roofs[0], rise=None, z_crown=None),),
    )
    with pytest.raises(HeatNotModelledError, match="roof rise"):
        geometry_summary_from_spec(missing_rise)

    zero_rise_vault = replace(
        vault_base,
        roofs=(replace(vault_base.roofs[0], rise=_exact(0.0)),),
    )
    g_zero = geometry_summary_from_spec(zero_rise_vault)
    assert cavity_from_spec(zero_rise_vault).volume == pytest.approx(g_zero.volume)

    # Opening & patch skip branches + diameter-only chimney & draft refusal branches
    dia_op = OpeningSpec(
        "round",
        "air-inlet",
        (),
        "chamber",
        "front",
        ("outside", "chamber"),
        "circle",
        None,
        None,
        None,
        _exact(0.1),
        None,
        None,
        _exact(1),
        None,
        None,
        None,
        "foot",
        _exact(0.1),
        None,
        None,
        (),
    )
    roof_op = replace(dia_op, name="r_op", face="roof", width=_exact(0.1), height=_exact(0.1))
    oob_front = replace(
        roof_op, name="oob_f", face="front", width=_exact(0.1), height=_exact(0.1), y=_exact(0.9)
    )
    oob_left = replace(
        roof_op, name="oob_l", face="left", width=_exact(0.1), height=_exact(0.1), x=_exact(0.9)
    )
    front_inlet = replace(
        dia_op, name="front_in", width=_exact(0.1), height=_exact(0.1), x=_exact(0.0), y=_exact(0.0)
    )
    cav_ops = cavity_from_spec(
        replace(coal_spec, openings=(dia_op, roof_op, oob_front, oob_left, front_inlet))
    )
    assert len(cav_ops.openings) == 5
    assert [p.name for p in cav_ops.patches] == ["front_in"]
    assert cav_ops.openings[0].area_each == pytest.approx(math.pi * 0.05**2)

    round_ch = ChimneySpec(
        "stack",
        None,
        None,
        None,
        "uniform",
        None,
        None,
        _exact(3.0),
        (
            ChimneySectionSpec(
                "s",
                None,
                "circle",
                None,
                None,
                _exact(0.2),
                None,
                _exact(1),
            ),
        ),
        (),
        None,
        None,
        None,
    )
    draft_round = draft_inputs_from_spec(
        replace(
            coal_spec,
            openings=(replace(front_inlet, name="ex", role="exit-flue"),),
            chimneys=(round_ch,),
            firing=FiringSpec(("down",), None, None, None, (), (), (), ()),
        )
    )
    assert draft_round.chimneys[0].area == pytest.approx(math.pi * 0.1**2)

    no_draft = replace(coal_spec, firing=FiringSpec(("none",), None, None, None, (), (), (), ()))
    with pytest.raises(HeatNotModelledError, match="no-draft"):
        draft_inputs_from_spec(no_draft)
    empty_draft = replace(coal_spec, firing=None, chimneys=())
    with pytest.raises(HeatNotModelledError, match="both missing"):
        draft_inputs_from_spec(empty_draft)

    # Missing linings for floor, roof, and walls via heat_model_from_spec
    ch0, rf0 = coal_spec.chambers[0], coal_spec.roofs[0]
    w_fuel = (FuelSpec("w", "wood", ("chamber",), _exact(0.15), _exact(19e6), None, None),)
    with pytest.raises(HeatNotModelledError, match=r"floor\.lining"):
        heat_model_from_spec(
            replace(coal_spec, fuels=w_fuel, chambers=(replace(ch0, floor_lining=None),)),
            load,
            n_rays=500,
        )
    with pytest.raises(HeatNotModelledError, match=r"roof\.lining"):
        heat_model_from_spec(
            replace(coal_spec, fuels=w_fuel, roofs=(replace(rf0, linings=()),)),
            load,
            n_rays=500,
        )
    with pytest.raises(HeatNotModelledError, match="no wall lining"):
        heat_model_from_spec(
            replace(coal_spec, fuels=w_fuel, chambers=(replace(ch0, walls=()),)),
            load,
            n_rays=500,
        )

    # Cylindrical flat roof, air floor, bordbar2014, open top, room patch, and bad element wall
    flat_round = _base_box_spec(
        plan="circle",
        diameter=_exact(0.8),
        roof_form="flat",
        roof_rise=0.0,
        on_ground=False,
        fuels=w_fuel,
    )
    m_round_flat = heat_model_from_spec(flat_round, load, wsgg="bordbar2014", n_rays=800, seed=98)
    assert next(f for f in m_round_flat.faces if f.name == "floor").wall.outside.kind == "air"

    open_top_spec = _base_box_spec(
        roof_form="open",
        roof_rise=0.0,
        openings=(front_inlet,),
        fuels=w_fuel,
    )
    m_open = heat_model_from_spec(open_top_spec, load, wsgg="bordbar2014", n_rays=800, seed=99)
    assert any(o.name == "open top" and o.kind == "room" for o in m_open.openings)
    assert any(o.name == "front_in" and o.kind == "room" for o in m_open.openings)

    with pytest.raises(HeatNotModelledError, match="targets are not given"):
        target_from_spec(open_top_spec)
    assert elements_from_spec(open_top_spec) is None

    el_spec = _base_box_spec(
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "nowhere"),),
                None,
                _exact(6000.0),
                _exact(240.0),
                None,
                None,
                "kanthal-a1",
            ),
        ),
        firing=FiringSpec(
            ("none",),
            None,
            None,
            None,
            (TargetSpec("top", "chamber", "6", None, True),),
            (),
            (),
            (),
        ),
    )
    with pytest.raises(HeatNotModelledError, match="not among chamber faces"):
        elements_from_spec(el_spec, faces=m_open.faces, areas={f.name: 0.3 for f in m_open.faces})


# --- 5. Wave-2: Partial shard lid, earth-backed walls, draft_path_from_spec, series_model ---


def _opening(
    name: str,
    role: str,
    host: str | None,
    face: str | None,
    joins: tuple[str, ...],
    *,
    width: float | None = None,
    height: float | None = None,
    diameter: float | None = None,
    area: float | None = None,
    total_area: float | None = None,
    count: float | None = 1.0,
    z_foot: float | None = None,
    z: float | None = None,
    shape: str = "rectangle",
    also: tuple[str, ...] = (),
    members: tuple[MemberSpec, ...] = (),
) -> OpeningSpec:
    return OpeningSpec(
        name=name,
        role=role,
        also=also,
        host=host,
        face=face,
        joins=joins,
        shape=shape,
        width=_exact(width) if width is not None else None,
        height=_exact(height) if height is not None else None,
        length=None,
        diameter=_exact(diameter) if diameter is not None else None,
        area=_exact(area) if area is not None else None,
        total_area=_exact(total_area) if total_area is not None else None,
        count=_exact(count) if count is not None else None,
        x=None,
        y=None,
        z=_exact(z) if z is not None else None,
        z_point="foot" if z_foot is not None else None,
        z_foot=_exact(z_foot) if z_foot is not None else None,
        behaviour=None,
        closure=None,
        states=(),
        members=members,
    )


def _two_chamber_climbing_spec(
    *,
    climb: float | None = 0.25,
    sloped_inside: bool = False,
    with_flues: bool = True,
    with_side_air: bool = True,
    roof_form: str = "vault",
    roof_rise: float = 0.18,
    chimney_round: bool = False,
) -> KilnSpec:
    wall_lin = _brick_lining("walls", ("all",), mat="ifb-k23", thick=0.1143)
    floor_lin = _brick_lining("floor", ("floor",), mat="ifb-k23", thick=0.1143)
    roof_lin = _brick_lining("roof", ("roof",), mat="ifb-k23", thick=0.1143)
    bw_lin = _brick_lining("between", ("all",), mat="ifb-k23", thick=0.2286)

    len1, len2, w = 1.0, 1.0, 0.9
    t_bw = 0.2286
    x2_from = len1 + t_bw
    z1 = 0.0
    z2 = x2_from * climb if climb is not None else 0.0
    z1_end = z1 + len1 * (climb or 0.0) if sloped_inside else z1

    ch1 = ChamberSpec(
        name="chamber-1",
        plan="rectangle",
        length=_exact(len1),
        width=_exact(w),
        diameter=None,
        sides=None,
        x_from=_exact(0.0),
        x_centre=_exact(0.5 * len1),
        y_centre=_exact(0.0),
        z_floor=_exact(z1),
        z_top=_exact(z1 + 0.9),
        stations=(),
        floor_surface="sloped" if sloped_inside else "flat",
        floor_thickness=_exact(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_stretches=(
            FloorStretchSpec(
                "s1",
                _exact(0.0),
                _exact(len1),
                _exact(z1),
                _exact(z1_end),
                "sloped" if sloped_inside else "flat",
            ),
        ),
        floor_lining=floor_lin,
    )
    ch2 = ChamberSpec(
        name="chamber-2",
        plan="rectangle",
        length=_exact(len2),
        width=_exact(w),
        diameter=None,
        sides=None,
        x_from=_exact(x2_from),
        x_centre=_exact(x2_from + 0.5 * len2),
        y_centre=_exact(0.0),
        z_floor=_exact(z2),
        z_top=_exact(z2 + 0.9),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf1 = RoofSpec(
        name="roof-1",
        over=("chamber-1",),
        form=roof_form,
        floor_of=None,
        profile="circular-segment" if roof_form == "vault" else None,
        spans="across" if roof_form == "vault" else None,
        springings=(SpringingSpec("s", "left", _exact(z1 + 0.9)),),
        rise=_exact(roof_rise),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    rf2 = RoofSpec(
        name="roof-2",
        over=("chamber-2",),
        form=roof_form,
        floor_of=None,
        profile="circular-segment" if roof_form == "vault" else None,
        spans="across" if roof_form == "vault" else None,
        springings=(SpringingSpec("s", "left", _exact(z2 + 0.9)),),
        rise=_exact(roof_rise),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    ops: list[OpeningSpec] = [
        _opening(
            "front-air",
            "air-inlet",
            "firebox",
            "front",
            ("outside", "firebox"),
            width=0.25,
            height=0.25,
            count=2.0,
            z_foot=-0.2,
        ),
        _opening(
            "exit-2",
            "exit-flue",
            "chamber-2",
            "back",
            ("chamber-2", "chimney"),
            width=0.22,
            height=0.25,
            count=1.0,
            z_foot=z2,
        ),
    ]
    if with_flues:
        ops.append(
            _opening(
                "flues-1-2",
                "flue",
                "wall-1-2",
                "back",
                ("chamber-1", "chamber-2"),
                width=0.15,
                height=0.25,
                count=3.0,
                z_foot=max(z1_end, z2) + 0.02,
            )
        )
    if with_side_air:
        ops.append(
            _opening(
                "side-2",
                "air-inlet",
                "chamber-2",
                "left",
                ("outside", "chamber-2"),
                width=0.18,
                height=0.18,
                count=2.0,
                z_foot=z2 + 0.1,
            )
        )
    sec = (
        ChimneySectionSpec("foot", None, "circle", None, None, _exact(0.32), None, _exact(1.0))
        if chimney_round
        else ChimneySectionSpec(
            "foot", None, "rectangle", _exact(0.30), _exact(0.30), None, None, _exact(1.0)
        )
    )
    return KilnSpec(
        id="synth-two-chamber",
        name="Synthetic two-chamber",
        mode="user",
        climb=_exact(climb) if climb is not None else None,
        chambers=(ch1, ch2),
        roofs=(rf1, rf2),
        walls=(WallSpec("wall-1-2", ("chamber-1", "chamber-2"), "across", _exact(t_bw), bw_lin),),
        fireboxes=(
            FireboxSpec(
                "firebox",
                ("chamber-1",),
                "main",
                "outside",
                None,
                (),
                "along",
                ("front",),
                _exact(0.6),
                _exact(0.5),
                None,
                _exact(0.4),
                None,
                None,
                None,
                _exact(-0.2),
                _exact(0.3),
                _exact(-0.15),
                None,
                None,
                (),
            ),
        ),
        openings=tuple(ops),
        bag_walls=(),
        flues=(),
        chimneys=(
            ChimneySpec(
                "chimney",
                "chamber-2",
                None,
                "beside",
                "uniform",
                _exact(z2),
                _exact(z2 + 4.0),
                _exact(4.0),
                (sec,),
                (),
            ),
        ),
        dampers=(),
        restraints=(),
        fuels=(
            FuelSpec(
                "wood", "wood", ("chamber-1", "chamber-2"), _exact(0.12), _exact(19e6), None, None
            ),
        ),
        burners=(),
        elements=(),
        oil_drips=(),
        firing=FiringSpec(
            ("climbing", "cross"),
            None,
            _exact(18000.0),
            None,
            (
                TargetSpec("t1", "chamber-1", "6", None, True),
                TargetSpec("t2", "chamber-2", "8", None, True),
            ),
            (),
            (),
            (),
        ),
        missing=(),
    )


def test_singh_partial_shard_lid_from_spec() -> None:
    singh = load_spec(DEFAULT_DESIGN2_DIR / "singh-lowfire.yaml")
    cav = cavity_from_spec(singh)
    assert "shard cover" in cav.face_names
    assert "exhaust port" in cav.face_names
    assert "open top" not in cav.face_names
    traced = rays.trace(cav.zones, cav.patches, rays=2_000, seed=11, volume=cav.volume)
    assert traced.lost == 0
    area_map = dict(zip(traced.names, traced.areas, strict=True))
    a_cov = area_map["shard cover"]
    a_exh = area_map["exhaust port"]
    assert a_cov / (a_cov + a_exh) == pytest.approx(0.8, rel=1e-3)

    # Synthetic Singh-style circular kiln with complete brick & fuel builds full ZoneModel
    w_fuel = (FuelSpec("wood", "wood", ("chamber",), _exact(0.12), _exact(19e6), None, None),)
    base_singh = _base_box_spec(
        "synth-singh",
        plan="circle",
        diameter=_exact(1.5),
        height=1.5,
        roof_form="open",
        roof_rise=None,
        on_ground=False,
        fuels=w_fuel,
        firing=FiringSpec(("up",), None, _exact(7 * 3600.0), None, (), (), (), ()),
    )
    rf_singh = replace(
        base_singh.roofs[0],
        cover_thickness=_exact(3.0 * IN),
        cover_share=_exact(0.8),
        linings=(),
    )
    sp_singh = replace(base_singh, roofs=(rf_singh,))
    load = Load(40.0, (-0.35, -0.35, 0.1), (0.35, 0.35, 1.0), 0.75, "Singh test")
    m_singh = heat_model_from_spec(sp_singh, load, n_rays=1_500, seed=12)
    shard_face = next(f for f in m_singh.faces if f.name == "shard cover")
    assert isinstance(shard_face.wall.outside.surface, pl.ShardOuterSurface)
    assert any(o.name == "exhaust port" and o.kind == "room" for o in m_singh.openings)
    assert any("Partial shard lid" in s.name for s in m_singh.steps)
    res = fi.fire(m_singh, fi.FixedInput(0.01), 600.0, (), sample=300.0)
    assert res.completed

    # Rectangular open top with 75% cover & custom lining layer (thickness inferred from layer)
    box_open = _base_box_spec("rect-shard", roof_form="open", roof_rise=0.0, fuels=w_fuel)
    box_shard_75 = replace(
        box_open,
        roofs=(
            replace(
                box_open.roofs[0],
                cover_share=_exact(0.75),
                cover_thickness=None,
                linings=(_brick_lining("shards", ("roof",), mat="ifb-k23", thick=0.06),),
            ),
        ),
    )
    box_load = Load(20.0, (-0.3, -0.3, 0.1), (0.3, 0.3, 0.8), 0.75, "rect shard test")
    m_rect_75 = heat_model_from_spec(box_shard_75, box_load, n_rays=1_000, seed=13)
    assert any(f.name == "shard cover" for f in m_rect_75.faces)
    assert any(o.name == "exhaust port" for o in m_rect_75.openings)

    # Full cover_share=1.0 on both rectangular and circular open tops (no exhaust port zone)
    rect_full = replace(
        box_open,
        roofs=(replace(box_open.roofs[0], cover_share=_exact(1.0), cover_thickness=_exact(0.05)),),
    )
    assert "exhaust port" not in cavity_from_spec(rect_full).face_names
    circ_full = replace(sp_singh, roofs=(replace(rf_singh, cover_share=_exact(1.0)),))
    assert "exhaust port" not in cavity_from_spec(circ_full).face_names

    # Custom layer without own thickness falls back to rf.cover_thickness
    no_ly_thick = LiningSpec(
        "shards",
        ("roof",),
        None,
        None,
        None,
        (LayerSpec("ifb-k23", "ifb-k23", None, None, None, None),),
        None,
        None,
    )
    cov_thick_only = replace(
        box_open,
        roofs=(
            replace(
                box_open.roofs[0],
                cover_share=_exact(0.8),
                cover_thickness=_exact(0.05),
                linings=(no_ly_thick,),
            ),
        ),
    )
    assert "shard cover" in cavity_from_spec(cov_thick_only).face_names

    # Partial lid error branches
    for bad_rf in (
        replace(rf_singh, cover_share=None),
        replace(rf_singh, cover_share=_exact(0.0)),
        replace(rf_singh, cover_thickness=None, linings=()),
        replace(rf_singh, cover_thickness=_exact(0.0)),
    ):
        with pytest.raises(HeatNotModelledError):
            cavity_from_spec(replace(sp_singh, roofs=(bad_rf,)))


def test_earth_backed_walls_from_spec() -> None:
    w_fuel = (FuelSpec("wood", "wood", ("chamber",), _exact(0.12), _exact(19e6), None, None),)
    base = _base_box_spec(
        "synth-earth",
        length=1.2,
        width=1.0,
        height=1.0,
        roof_form="vault",
        roof_rise=0.2,
        on_ground=False,
        fuels=w_fuel,
        firing=FiringSpec(("cross",), None, _exact(36 * 3600.0), None, (), (), (), ()),
    )
    earth_back = replace(
        _brick_lining("back", ("back",), mat="firebrick-medium-duty-smithfield", thick=0.1143),
        backing_by="hillside",
        z_from=None,
        z_to=None,
    )
    earth_left_half = replace(
        _brick_lining("left", ("left",), mat="firebrick-medium-duty-smithfield", thick=0.1143),
        backing_by="earth",
        z_from=_exact(0.0),
        z_to=_exact(0.5),
    )
    other_walls = _brick_lining("other", ("front", "right"), mat="ifb-k23", thick=0.1143)
    ch_earth = replace(base.chambers[0], walls=(earth_back, earth_left_half, other_walls))
    sp_earth = replace(base, chambers=(ch_earth,))
    load = Load(25.0, (-0.3, -0.25, 0.05), (0.3, 0.25, 0.6), 0.75, "earth test")

    model = heat_model_from_spec(sp_earth, load, n_rays=1_500, seed=21)
    back_face = next(f for f in model.faces if f.name == "back")
    left_face = next(f for f in model.faces if f.name == "left")
    front_face = next(f for f in model.faces if f.name == "front")
    assert back_face.wall.outside.kind == "earth"
    assert isinstance(back_face.wall.outside.surface, gr.BuriedWallSurface)
    assert back_face.wall.outside.surface.buried_share == pytest.approx(1.0)
    assert left_face.wall.outside.kind == "earth"
    assert isinstance(left_face.wall.outside.surface, gr.BuriedWallSurface)
    assert left_face.wall.outside.surface.buried_share == pytest.approx(0.5)
    assert front_face.wall.outside.kind == "air"
    assert any("Earth-backed wall" in s.name for s in model.steps)

    # Firing duration override works when firing.time is None; missing duration refuses honestly
    no_time = replace(sp_earth, firing=FiringSpec(("cross",), None, None, None, (), (), (), ()))
    with pytest.raises(HeatNotModelledError, match="firing duration"):
        heat_model_from_spec(no_time, load, n_rays=500)
    with pytest.raises(HeatNotModelledError, match="must be > 0"):
        heat_model_from_spec(no_time, load, n_rays=500, earth_duration=0.0)
    m_override = heat_model_from_spec(no_time, load, n_rays=800, earth_duration=24 * 3600.0)
    assert next(f for f in m_override.faces if f.name == "back").wall.outside.kind == "earth"


def test_draft_path_from_spec_success_and_honest_refusals() -> None:
    wood_f = gas.wood(0.12, 19e6)
    prod = gas.products(wood_f, 1.1, fs.DEFAULT_AMBIENT_K)

    # 1. fast-fire.yaml direct draft path
    ff = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    p_ff = draft_path_from_spec(ff)
    assert isinstance(p_ff, dr.Path)
    d_ff = dr.draw(p_ff, {"firebox": 1200.0, "chamber": 1300.0, "stack": 1100.0}, prod)
    assert d_ff.air > 0.0

    # 2. singh-lowfire.yaml updraft with partial shard lid exhaust
    singh = load_spec(DEFAULT_DESIGN2_DIR / "singh-lowfire.yaml")
    p_singh = draft_path_from_spec(singh)
    d_singh = dr.draw(p_singh, {"firebox": 1150.0, "chamber": 1250.0}, prod)
    assert d_singh.air > 0.0

    # 3. anagama-hole.yaml sloped tube (end="hi" draws more than end="lo")
    ana = load_spec(DEFAULT_DESIGN2_DIR / "anagama-hole.yaml")
    p_ana_lo = draft_path_from_spec(ana, end="lo")
    p_ana_hi = draft_path_from_spec(ana, end="hi")
    d_ana_lo = dr.draw(p_ana_lo, {"chamber": 1300.0, "stack": 1100.0}, prod)
    d_ana_hi = dr.draw(p_ana_hi, {"chamber": 1300.0, "stack": 1100.0}, prod)
    assert d_ana_hi.air > d_ana_lo.air > 0.0

    # 4. Multi-chamber draft_path_from_spec with stage & mouth_open in {1.0, 0.5, 0.0}
    two_ch = _two_chamber_climbing_spec(climb=0.25, with_flues=True, with_side_air=True)
    p_base = draft_path_from_spec(two_ch)
    p_open = draft_path_from_spec(two_ch, stage=1, mouth_open=1.0)
    p_half = draft_path_from_spec(two_ch, stage=1, mouth_open=0.5)
    p_shut = draft_path_from_spec(two_ch, stage=1, mouth_open=0.0)
    temps_2 = {"firebox": 1000.0, "chamber 1": 1200.0, "chamber 2": 1350.0, "stack": 1100.0}
    assert dr.draw(p_base, temps_2, prod).air > 0.0
    assert dr.draw(p_open, temps_2, prod).air > dr.draw(p_half, temps_2, prod).air > 0.0
    assert dr.draw(p_shut, temps_2, prod).air > 0.0
    assert any("closed for the stage" in (s.note or "") for s in p_shut.steps)

    # Round chimney, FlueSpec inter-chamber flues, and updraft closed-roof with exit-flue
    two_ch_flue_spec = replace(
        _two_chamber_climbing_spec(climb=None, with_flues=False, chimney_round=True),
        flues=(
            FlueSpec(
                "f12",
                "flue",
                ("chamber-1", "chamber-2"),
                (),
                "along",
                _exact(0.15),
                _exact(0.25),
                None,
                None,
                None,
                None,
                _exact(3.0),
                _exact(0.05),
                _exact(0.30),
            ),
        ),
    )
    assert dr.draw(draft_path_from_spec(two_ch_flue_spec), temps_2, prod).air > 0.0

    up_box = _base_box_spec(
        "up-box",
        roof_form="flat",
        roof_rise=0.0,
        openings=(
            _opening(
                "in", "air-inlet", "chamber", "front", ("outside", "chamber"), width=0.2, height=0.2
            ),
            _opening(
                "ex", "exit-flue", "roof", "crown", ("chamber", "outside"), area=0.04, count=1.0
            ),
        ),
        firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
    )
    assert dr.draw(draft_path_from_spec(up_box), {"chamber": 1200.0}, prod).air > 0.0

    # Honest refusals
    for bad_spec in (
        load_spec(DEFAULT_DESIGN2_DIR / "electric-car-45.yaml"),
        load_spec(DEFAULT_DESIGN2_DIR / "olsen-kit-24.yaml"),
        replace(up_box, firing=FiringSpec(("none",), None, None, None, (), (), (), ())),
        replace(up_box, firing=None, chimneys=()),
        replace(up_box, chambers=()),
        replace(
            up_box,
            burners=(
                BurnersSpec("b", "chamber", "venturi", _exact(2), None, None, (), None, None),
            ),
            fireboxes=two_ch.fireboxes,
        ),
        replace(up_box, openings=()),  # missing front intake
        replace(
            up_box,
            openings=(
                _opening(
                    "in",
                    "air-inlet",
                    "chamber",
                    "front",
                    ("outside", "chamber"),
                    total_area=0.04,
                    count=2.0,
                ),
            ),
            firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
        ),  # missing updraft exit flues
        replace(
            up_box,
            openings=(up_box.openings[0],),
            firing=FiringSpec(("cross",), None, None, None, (), (), (), ()),
        ),  # missing chimney
    ):
        with pytest.raises(HeatNotModelledError):
            draft_path_from_spec(bad_spec)

    with pytest.raises(HeatNotModelledError, match="mouth_open"):
        draft_path_from_spec(up_box, mouth_open=1.5)
    with pytest.raises(HeatNotModelledError, match="segments"):
        draft_path_from_spec(two_ch, segments=2)
    with pytest.raises(HeatNotModelledError, match="stage"):
        draft_path_from_spec(up_box, stage=2)
    with pytest.raises(HeatNotModelledError, match="no sized side air"):
        draft_path_from_spec(
            _two_chamber_climbing_spec(with_side_air=False), stage=1, mouth_open=0.0
        )


def test_series_model_from_spec_sloped_tube_and_multichamber() -> None:
    # 1. Sloped single tube (Tamba-style 14° tube, segmented into 3 zones along climb)
    climb_14 = math.tan(math.radians(14.0))
    tube_len = 3.0
    tube = replace(
        _base_box_spec(
            "tamba-tube",
            length=tube_len,
            width=1.2,
            height=0.9,
            roof_form="vault",
            roof_rise=0.3,
            roof_spans="across",
            on_ground=True,
            openings=(
                _opening(
                    "mouth",
                    "mouth",
                    "chamber",
                    "front",
                    ("outside", "chamber"),
                    width=0.4,
                    height=0.3,
                    z_foot=0.0,
                ),
                _opening(
                    "exit",
                    "exit-flue",
                    "chamber",
                    "back",
                    ("chamber", "chimney"),
                    width=0.25,
                    height=0.25,
                    z_foot=tube_len * climb_14,
                ),
            ),
            chimneys=(
                ChimneySpec(
                    "chimney",
                    "chamber",
                    None,
                    "beside",
                    "uniform",
                    _exact(tube_len * climb_14),
                    _exact(tube_len * climb_14 + 3.0),
                    _exact(3.0),
                    (
                        ChimneySectionSpec(
                            "foot",
                            None,
                            "rectangle",
                            _exact(0.28),
                            _exact(0.28),
                            None,
                            None,
                            _exact(1.0),
                        ),
                    ),
                    (),
                ),
            ),
            fuels=(FuelSpec("wood", "wood", ("chamber",), _exact(0.12), _exact(19e6), None, None),),
            firing=FiringSpec(("cross", "climbing"), None, None, None, (), (), (), ()),
        ),
        climb=_exact(climb_14),
    )
    tube_loads = [
        Load(15.0, (-1.4, -0.35, 0.05), (-0.6, 0.35, 0.65), 0.75, "seg 1"),
        Load(15.0, (-0.4, -0.35, 0.05), (0.4, 0.35, 0.65), 0.75, "seg 2"),
        Load(15.0, (0.6, -0.35, 0.05), (1.4, 0.35, 0.65), 0.75, "seg 3"),
    ]
    m_tube = series_model_from_spec(tube, tube_loads, segments=3, n_rays=1_500, seed=31)
    assert len(m_tube.gas) == 3
    assert len(m_tube.settings) == 3
    assert isinstance(m_tube.exchange, gasrad.ZonesExchange)
    assert m_tube.path is not None
    assert m_tube.path.zones == ("chamber 1", "chamber 2", "chamber 3", "stack")

    res_tube = fi.fire(m_tube, fi.MaxFire(), 600.0, (), sample=300.0)
    assert res_tube.completed
    assert res_tube.t_settings[-1, 0] > m_tube.t_room

    # segments=1 delegates cleanly to single-zone model
    m_one = series_model_from_spec(
        tube,
        [Load(40.0, (-1.0, -0.35, 0.05), (1.0, 0.35, 0.65), 0.75, "whole")],
        segments=1,
        n_rays=800,
    )
    assert len(m_one.gas) == 1

    # 2. Multi-chamber climbing kiln with sloped chamber 1 floor, flues, and staged firing
    two_ch = _two_chamber_climbing_spec(
        climb=0.25, sloped_inside=True, with_flues=True, with_side_air=True
    )
    # Pass chamber-local load coordinates to verify automatic local-to-global shift support
    local_loads = [
        Load(20.0, (-0.3, -0.25, 0.30), (0.3, 0.25, 0.75), 0.75, "ch1 load"),
        Load(20.0, (-0.3, -0.25, 0.05), (0.3, 0.25, 0.70), 0.75, "ch2 load"),
    ]
    m_row = series_model_from_spec(two_ch, local_loads, n_rays=1_500, seed=32)
    assert len(m_row.gas) == 2
    assert isinstance(m_row.exchange, gasrad.ZonesExchange)
    assert m_row.path is not None
    shared_back = next(f for f in m_row.faces if f.name == "back 1")
    assert shared_back.back == "front 2"
    assert shared_back.zone == 0
    assert shared_back.back_zone == 1
    assert shared_back.back_emissivity is not None
    assert any(f.name == "flues 1" and f.wall.outside.kind == "adiabatic" for f in m_row.faces)
    assert any(f.name == "flues 2 in" and f.wall.outside.kind == "adiabatic" for f in m_row.faces)

    # Staged firing across both chambers (front MaxFire + chamber 2 with half-open mouth)
    p_st2 = draft_path_from_spec(two_ch, stage=1, mouth_open=0.5)
    staged = se.fire_stages(
        m_row,
        [
            se.Stage(0, fi.MaxFire(), 340.0, 600.0, m_row.path, 0, True, "ch1"),
            se.Stage(
                1, se.Ramp(600.0, "stoker"), 360.0, 600.0, p_st2, 1, True, "ch2", mouth_open=0.5
            ),
        ],
        sample=300.0,
        rtol=1e-4,
    )
    assert staged.firing.completed
    assert staged.times[0] is not None

    # 3. Multi-chamber sail-dome row (Hollyweird geometry) + along-vault segmented tube
    dome_row = _two_chamber_climbing_spec(
        climb=None, roof_form="dome", roof_rise=0.22, with_flues=False
    )
    m_dome_row = series_model_from_spec(dome_row, local_loads, n_rays=1_000, seed=33)
    assert len(m_dome_row.gas) == 2

    along_tube = replace(
        tube,
        roofs=(replace(tube.roofs[0], spans="along"),),
        climb=None,
    )
    m_along = series_model_from_spec(along_tube, tube_loads, segments=3, n_rays=800, seed=34)
    assert len(m_along.gas) == 3

    # 4. Real multi-chamber reference specs refuse honestly where data are absent
    for kid in ("kitade-tojilo.yaml", "hollyweird.yaml"):
        sp = load_spec(DEFAULT_DESIGN2_DIR / kid)
        with pytest.raises(HeatNotModelledError):
            series_model_from_spec(sp, local_loads, n_rays=500)

    # Error branches: segments < 1, wrong load count, nested muffle, bad loads, oversized flues
    with pytest.raises(HeatNotModelledError, match="segments"):
        series_model_from_spec(tube, tube_loads[:1], segments=0)
    with pytest.raises(HeatNotModelledError, match="expected 3 loads"):
        series_model_from_spec(tube, tube_loads[:2], segments=3)
    with pytest.raises(HeatNotModelledError, match="lies outside"):
        series_model_from_spec(
            tube,
            [
                Load(10.0, (-1.4, -0.35, 0.05), (1.0, 0.35, 0.65), 0.75, "bad"),
                tube_loads[1],
                tube_loads[2],
            ],
            segments=3,
        )
    with pytest.raises(HeatNotModelledError, match="nested chamber"):
        series_model_from_spec(
            load_spec(DEFAULT_DESIGN2_DIR / "kenzan-muffle.yaml"),
            local_loads,
            wood=Wood(0.12, 19e6, "test"),
        )
    with pytest.raises(HeatNotModelledError, match="no WallSpec"):
        series_model_from_spec(replace(two_ch, walls=()), local_loads, n_rays=500)


def test_wave2_coverage_edge_branches() -> None:
    wood_f = gas.wood(0.12, 19e6)
    prod = gas.products(wood_f, 1.1, fs.DEFAULT_AMBIENT_K)

    # 1. Opening & FlueSpec dimension variants + error branches
    m_op = _opening(
        "m",
        "air-inlet",
        "chamber",
        "front",
        ("outside", "chamber"),
        width=0.2,
        height=0.2,
        count=None,
        members=(
            MemberSpec(2, None, (), None, None, None, None, None, None, None, None, None, ()),
        ),
    )
    sp_m = _base_box_spec(
        "mem-op",
        roof_form="flat",
        roof_rise=0.0,
        openings=(
            m_op,
            _opening(
                "ex", "exit-flue", "roof", "crown", ("chamber", "outside"), width=0.2, height=0.2
            ),
        ),
        firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
    )
    assert dr.draw(draft_path_from_spec(sp_m), {"chamber": 1200.0}, prod).air > 0.0

    for bad_op in (
        replace(m_op, count=_exact(0.0), members=()),
        replace(m_op, width=None, height=None),
    ):
        with pytest.raises(HeatNotModelledError):
            draft_path_from_spec(replace(sp_m, openings=(bad_op, sp_m.openings[1])))

    # FlueSpec with diameter, area, and missing dimensions
    fl_dia = FlueSpec(
        "f",
        "flue",
        ("chamber-1", "chamber-2"),
        (),
        None,
        None,
        None,
        None,
        _exact(0.2),
        None,
        None,
        None,
        None,
        None,
    )
    fl_area = replace(fl_dia, diameter=None, area=_exact(0.04))
    fl_bad = replace(fl_dia, diameter=None, area=None)
    two_ch = _two_chamber_climbing_spec(climb=None, with_flues=False)
    for fl in (fl_dia, fl_area):
        p = draft_path_from_spec(replace(two_ch, flues=(fl,)))
        assert isinstance(p, dr.Path)
    with pytest.raises(HeatNotModelledError, match="flue dimensions"):
        draft_path_from_spec(replace(two_ch, flues=(fl_bad,)))

    # 2. Separating wall thickness from lining.known_thickness and x_from gap, plus missing
    bw_no_thick = WallSpec(
        "wall-1-2",
        ("chamber-1", "chamber-2"),
        "across",
        None,
        _brick_lining("between", ("all",), mat="ifb-k23", thick=0.2286),
    )
    assert isinstance(draft_path_from_spec(replace(two_ch, walls=(bw_no_thick,))), dr.Path)
    assert isinstance(draft_path_from_spec(replace(two_ch, walls=())), dr.Path)
    with pytest.raises(HeatNotModelledError, match="separating wall thickness"):
        draft_path_from_spec(
            replace(
                two_ch,
                walls=(),
                chambers=(two_ch.chambers[0], replace(two_ch.chambers[1], x_from=None)),
            )
        )

    # 3. _known_face_thickness on floor/roof/missing, door-hosted intake, and unhosted intake
    door_hosted = _base_box_spec(
        "door-host",
        roof_form="flat",
        roof_rise=0.0,
        openings=(
            _opening(
                "d1", "door", "chamber", "front", ("outside", "chamber"), width=0.4, height=0.5
            ),
            _opening(
                "in1", "air-inlet", "d1", "roof", ("outside", "chamber"), width=0.2, height=0.2
            ),
            _opening(
                "ex1", "exit-flue", "chamber", "back", ("chamber", "chimney"), width=0.2, height=0.2
            ),
        ),
        chimneys=(
            ChimneySpec(
                "cm",
                "chamber",
                None,
                "beside",
                None,
                _exact(0.0),
                _exact(3.0),
                None,
                (ChimneySectionSpec("s", None, "rectangle", None, None, None, _exact(0.06), None),),
                (),
            ),
        ),
        firing=FiringSpec(("cross",), None, None, None, (), (), (), ()),
    )
    assert isinstance(draft_path_from_spec(door_hosted), dr.Path)

    # Unhosted intake on single chamber + floor-thickness passage
    unhosted_in = _opening(
        "in_u", "burner-port", None, "floor", (), width=0.1, height=0.1, count=4.0
    )
    sp_unhosted = replace(
        door_hosted,
        openings=(
            unhosted_in,
            _opening(
                "ex_u",
                "exit-flue",
                "chamber",
                "back",
                ("chamber", "chimney"),
                width=0.2,
                height=0.2,
            ),
        ),
    )
    assert isinstance(draft_path_from_spec(sp_unhosted), dr.Path)

    # Chimney refusals: missing height/z_top, sections, section size, or exit flues
    cm0 = door_hosted.chimneys[0]
    for bad_cm in (
        replace(cm0, height=None, z_top=None),
        replace(cm0, sections=()),
        replace(cm0, sections=(ChimneySectionSpec("s", None, None, None, None, None, None, None),)),
    ):
        with pytest.raises(HeatNotModelledError):
            draft_path_from_spec(replace(door_hosted, chimneys=(bad_cm,)))

    # Direct chimney rising from chamber with no explicit exit flues works;
    # beside/flue-fed chimney without exit flues refuses
    no_exits = replace(door_hosted, openings=(door_hosted.openings[0], door_hosted.openings[1]))
    assert isinstance(draft_path_from_spec(no_exits), dr.Path)
    with pytest.raises(HeatNotModelledError, match="exit flues"):
        draft_path_from_spec(replace(no_exits, chimneys=(replace(cm0, rises_from="flue"),)))
    with pytest.raises(HeatNotModelledError, match="exit flue geometry"):
        draft_path_from_spec(
            replace(
                door_hosted,
                openings=(
                    door_hosted.openings[0],
                    door_hosted.openings[1],
                    replace(door_hosted.openings[2], width=None, height=None),
                ),
            )
        )

    # Open-top cover_share=1.0 refused; bare open-top accepted; updraft bad exit refused
    open_b = _base_box_spec(
        "open-d",
        roof_form="open",
        roof_rise=0.0,
        openings=(
            _opening(
                "in", "mouth", "chamber", "front", ("outside", "chamber"), width=0.2, height=0.2
            ),
        ),
        firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
    )
    assert isinstance(draft_path_from_spec(open_b), dr.Path)
    with pytest.raises(HeatNotModelledError, match="no open exhaust"):
        draft_path_from_spec(
            replace(
                open_b,
                roofs=(
                    replace(open_b.roofs[0], cover_share=_exact(1.0), cover_thickness=_exact(0.05)),
                ),
            )
        )
    with pytest.raises(HeatNotModelledError, match="updraft exit flue"):
        draft_path_from_spec(
            replace(
                sp_m,
                openings=(
                    sp_m.openings[0],
                    replace(sp_m.openings[1], width=None, height=None),
                ),
            )
        )

    # 4. series_model_from_spec: multi-chamber along-vault, segmented open-top,
    # updraft flow + omitted draft, non-rect tube, load hi<=lo, and flue room errors
    along_2ch = _two_chamber_climbing_spec(
        climb=None, roof_form="vault", roof_rise=0.18, with_flues=False
    )
    along_2ch = replace(
        along_2ch,
        roofs=(
            replace(along_2ch.roofs[0], spans="along"),
            replace(along_2ch.roofs[1], spans="along"),
        ),
        openings=(),  # triggers draft_path_from_spec omission note in series_model_from_spec
        firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
    )
    loads_2 = [
        Load(15.0, (-0.3, -0.25, 0.05), (0.3, 0.25, 0.65), 0.75, "c1"),
        Load(15.0, (-0.3, -0.25, 0.05), (0.3, 0.25, 0.65), 0.75, "c2"),
    ]
    m_along_2 = series_model_from_spec(along_2ch, loads_2, n_rays=800, seed=51)
    assert m_along_2.path is None
    assert any(s.name == "Draft path omitted" for s in m_along_2.steps)

    # Segmented open-top with partial shard lid (cover_share=0.8 and cover_share=1.0)
    w_fuel = (FuelSpec("w", "wood", ("chamber",), _exact(0.12), _exact(19e6), None, None),)
    seg_open = _base_box_spec(
        "seg-open", length=2.0, width=0.8, height=0.8, roof_form="open", roof_rise=0.0, fuels=w_fuel
    )
    seg_loads = [
        Load(10.0, (-0.9, -0.25, 0.05), (-0.1, 0.25, 0.5), 0.75, "s1"),
        Load(10.0, (0.1, -0.25, 0.05), (0.9, 0.25, 0.5), 0.75, "s2"),
    ]
    m_seg_cov = series_model_from_spec(
        replace(
            seg_open,
            roofs=(
                replace(seg_open.roofs[0], cover_share=_exact(0.8), cover_thickness=_exact(0.05)),
            ),
        ),
        seg_loads,
        segments=2,
        n_rays=800,
        seed=52,
    )
    assert any(f.name == "shard cover 1" for f in m_seg_cov.faces)
    assert any(o.name == "exhaust port 1" for o in m_seg_cov.openings)

    m_seg_full = series_model_from_spec(
        replace(
            seg_open,
            roofs=(
                replace(seg_open.roofs[0], cover_share=_exact(1.0), cover_thickness=_exact(0.05)),
            ),
        ),
        seg_loads,
        segments=2,
        n_rays=800,
        seed=53,
    )
    assert not any("exhaust port" in o.name for o in m_seg_full.openings)

    # Electric segmented tube
    el_tube = _base_box_spec(
        "el-tube",
        length=2.0,
        width=0.8,
        height=0.8,
        roof_form="flat",
        roof_rise=0.0,
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"),),
                None,
                _exact(8000.0),
                _exact(240.0),
                None,
                None,
                "kanthal-a1",
            ),
        ),
        firing=FiringSpec(
            ("none",), None, None, None, (TargetSpec("t", "chamber", "6", None, True),), (), (), ()
        ),
    )
    m_el_tube = series_model_from_spec(el_tube, seg_loads, segments=2, n_rays=800, seed=54)
    assert m_el_tube.elements is not None

    # series_model_from_spec error branches
    with pytest.raises(HeatNotModelledError, match="no chambers"):
        series_model_from_spec(replace(seg_open, chambers=()), seg_loads)
    with pytest.raises(HeatNotModelledError, match="expected 1 load"):
        series_model_from_spec(seg_open, seg_loads, segments=1)
    with pytest.raises(HeatNotModelledError, match="rectangular plan"):
        series_model_from_spec(
            _base_box_spec(
                plan="circle", diameter=_exact(1.0), roof_form="flat", roof_rise=0.0, fuels=w_fuel
            ),
            seg_loads,
            segments=2,
        )
    with pytest.raises(HeatNotModelledError, match="rectangular chambers"):
        series_model_from_spec(
            replace(
                along_2ch,
                chambers=(
                    replace(along_2ch.chambers[0], plan="circle", diameter=_exact(1.0)),
                    along_2ch.chambers[1],
                ),
            ),
            loads_2,
        )
    with pytest.raises(HeatNotModelledError, match="hi > lo"):
        series_model_from_spec(
            seg_open,
            [Load(10.0, (-0.1, -0.2, 0.1), (-0.5, 0.2, 0.4), 0.75, "bad"), seg_loads[1]],
            segments=2,
        )
    two_ch_fl = _two_chamber_climbing_spec(climb=None, with_flues=True)
    bad_fl = replace(two_ch_fl.openings[2], width=_exact(0.45), count=_exact(3.0))
    with pytest.raises(HeatNotModelledError, match="exceed shared width"):
        series_model_from_spec(
            replace(two_ch_fl, openings=(two_ch_fl.openings[0], two_ch_fl.openings[1], bad_fl)),
            loads_2,
            n_rays=500,
        )
    tall_fl = replace(two_ch_fl.openings[2], height=_exact(1.5))
    with pytest.raises(HeatNotModelledError, match="insufficient flue room"):
        series_model_from_spec(
            replace(two_ch_fl, openings=(two_ch_fl.openings[0], two_ch_fl.openings[1], tall_fl)),
            loads_2,
            n_rays=500,
        )


# --- 6. Wave-4: Multi-chamber geometry, oval/polygon plans, two-way flows, unlocked draft ---


def test_geometry_summary_oval_polygon_and_multichamber() -> None:
    # 1. Oval chamber plans: flat, dome, vault, diameter fallback, ground_from_spec, cavity refusal
    oval_flat = replace(
        _base_box_spec(
            "oval-flat",
            plan="oval",
            length=1.4,
            width=1.0,
            height=0.8,
            roof_form="flat",
            roof_rise=None,
            on_ground=True,
        ),
        chambers=(
            replace(
                _base_box_spec(height=0.8, roof_form="flat", roof_rise=None).chambers[0],
                plan="oval",
                length=_exact(1.4),
                width=_exact(1.0),
            ),
        ),
    )
    g_of = geometry_summary_from_spec(oval_flat)
    assert g_of.plan == "oval"
    assert g_of.floor_area == pytest.approx(math.pi * 0.7 * 0.5)
    assert g_of.volume == pytest.approx(g_of.floor_area * 0.8)
    assert ground_from_spec(oval_flat).radius > 0.5
    with pytest.raises(HeatNotModelledError, match="oval chamber"):
        cavity_from_spec(oval_flat)

    # Oval dome & vault
    oval_dome = replace(
        oval_flat,
        roofs=(
            replace(
                oval_flat.roofs[0],
                form="dome",
                rise=_exact(0.25),
                springings=(SpringingSpec("s", "left", _exact(0.8)),),
            ),
        ),
    )
    g_od = geometry_summary_from_spec(oval_dome)
    assert g_od.volume == pytest.approx(
        g_of.floor_area * 0.8 + (math.pi * 0.25 / 6.0) * (3.0 * 0.7 * 0.5 + 0.25**2)
    )

    oval_vault = replace(
        oval_flat,
        roofs=(
            replace(
                oval_flat.roofs[0],
                form="vault",
                spans="across",
                rise=_exact(0.25),
                springings=(SpringingSpec("s", "left", _exact(0.8)),),
            ),
        ),
    )
    g_ov = geometry_summary_from_spec(oval_vault)
    assert g_ov.volume > g_of.volume

    # Oval diameter fallback & missing length/width refusal
    oval_dia = replace(
        oval_flat,
        chambers=(replace(oval_flat.chambers[0], length=None, width=None, diameter=_exact(1.2)),),
    )
    assert geometry_summary_from_spec(oval_dia).floor_area == pytest.approx(math.pi * 0.6**2)
    with pytest.raises(HeatNotModelledError, match="length"):
        geometry_summary_from_spec(
            replace(oval_flat, chambers=(replace(oval_flat.chambers[0], length=None),))
        )

    # 2. Polygon plans: octagon with diameter, width fallback, sides=None, invalid sides < 3
    octa = _base_box_spec(
        "octa",
        plan="polygon",
        diameter=_exact(1.0),
        sides=8,
        height=0.9,
        roof_form="flat",
        roof_rise=None,
    )
    g_oct = geometry_summary_from_spec(octa)
    assert g_oct.plan == "polygon"
    assert g_oct.floor_area == pytest.approx(8 * 0.5**2 * math.tan(math.pi / 8))

    poly_w = replace(
        octa,
        chambers=(replace(octa.chambers[0], diameter=None, width=_exact(1.0)),),
    )
    assert geometry_summary_from_spec(poly_w).floor_area == pytest.approx(g_oct.floor_area)

    poly_no_sides = replace(octa, chambers=(replace(octa.chambers[0], sides=None),))
    assert geometry_summary_from_spec(poly_no_sides).floor_area == pytest.approx(math.pi * 0.5**2)

    poly_bad_sides = replace(octa, chambers=(replace(octa.chambers[0], sides=2),))
    with pytest.raises(HeatNotModelledError, match=">= 3 sides"):
        geometry_summary_from_spec(poly_bad_sides)

    # 3. Multi-chamber total volume and floor_area summation on real and synthetic specs
    for kid in ("bidai.yaml", "hollyweird.yaml", "kitade-tojilo.yaml", "hotchkiss-raw-clay.yaml"):
        sp = load_spec(DEFAULT_DESIGN2_DIR / kid)
        total = geometry_summary_from_spec(sp)
        parts = [geometry_summary_from_spec(sp, ch.name) for ch in sp.chambers]
        assert total.floor_area == pytest.approx(sum(p.floor_area for p in parts))
        assert total.volume == pytest.approx(sum(p.volume for p in parts))

    # Synthetic mixed-plan / mixed-roof multi-chamber summation
    two_ch = _two_chamber_climbing_spec(climb=0.2, with_flues=False)
    mixed = replace(
        two_ch,
        chambers=(
            two_ch.chambers[0],
            replace(
                two_ch.chambers[1],
                plan="circle",
                length=None,
                width=None,
                diameter=_exact(1.0),
                z_top=None,
            ),
        ),
        roofs=(
            two_ch.roofs[0],
            replace(two_ch.roofs[1], form="flat", rise=None, spans=None, springings=()),
        ),
    )
    # Give chamber-2 explicit z_top for flat roof height
    mixed = replace(
        mixed,
        chambers=(mixed.chambers[0], replace(mixed.chambers[1], z_top=_exact(1.2))),
    )
    g_mix = geometry_summary_from_spec(mixed)
    g_m1 = geometry_summary_from_spec(mixed, "chamber-1")
    g_m2 = geometry_summary_from_spec(mixed, "chamber-2")
    assert g_mix.plan == "mixed"
    assert g_mix.roof_form == "mixed"
    assert g_mix.floor_area == pytest.approx(g_m1.floor_area + g_m2.floor_area)
    assert g_mix.volume == pytest.approx(g_m1.volume + g_m2.volume)

    # Multi-chamber with any unmodelled chamber refuses honestly rather than silently dropping it
    with pytest.raises(HeatNotModelledError):
        geometry_summary_from_spec(load_spec(DEFAULT_DESIGN2_DIR / "kenzan-muffle.yaml"))
    with pytest.raises(HeatNotModelledError):
        geometry_summary_from_spec(load_spec(DEFAULT_DESIGN2_DIR / "miravet.yaml"))


def test_opening_two_way_flows_across_all_regimes() -> None:
    wood_f = gas.wood(0.12, 19e6)
    prod = gas.products(wood_f, 1.1, fs.DEFAULT_AMBIENT_K)

    # Build a synthetic kiln with openings strictly below, spanning, and strictly above z_neutral,
    # plus skipped openings (circular, unbounded z_foot, non-positive/missing count, member count).
    two_ch = _two_chamber_climbing_spec(climb=None, with_flues=True, with_side_air=True)
    base = _base_box_spec(
        "tw-box",
        length=1.0,
        width=1.0,
        height=2.0,
        roof_form="flat",
        roof_rise=0.0,
        openings=(
            _opening(
                "low-in",
                "air-inlet",
                "chamber",
                "front",
                ("outside", "chamber"),
                width=0.3,
                height=0.2,
                count=1.0,
                z_foot=0.0,
            ),
            _opening(
                "ex",
                "exit-flue",
                "chamber",
                "back",
                ("chamber", "chimney"),
                width=0.2,
                height=0.2,
                count=1.0,
                z_foot=0.0,
            ),
        ),
        chimneys=(
            ChimneySpec(
                "cm",
                "chamber",
                None,
                "beside",
                None,
                _exact(0.0),
                _exact(4.0),
                _exact(4.0),
                (
                    ChimneySectionSpec(
                        "foot", None, "rectangle", _exact(0.25), _exact(0.25), None, None, _exact(1)
                    ),
                ),
                (),
            ),
        ),
        firing=FiringSpec(("cross",), None, None, None, (), (), (), ()),
    )
    path = draft_path_from_spec(base)
    temps = {"chamber": 1300.0, "stack": 1100.0}
    d = dr.draw(path, temps, prod)
    z_np = dr.neutral_plane(path, temps, d.air, prod)
    assert z_np is not None
    assert z_np > 0.25

    rich_ops = (
        # Below z_neutral -> pure inflow
        _opening(
            "low-in",
            "air-inlet",
            "chamber",
            "front",
            ("outside", "chamber"),
            width=0.3,
            height=0.2,
            count=1.0,
            z_foot=0.0,
        ),
        # Spanning z_neutral -> two-way exchange (with count=2 scaling)
        _opening(
            "mid-door",
            "door",
            "chamber",
            "right",
            ("outside", "chamber"),
            width=0.4,
            height=0.6,
            count=2.0,
            z_foot=max(0.0, z_np - 0.3),
        ),
        # Strictly above z_neutral -> pure outflow (count via members)
        _opening(
            "high-spy",
            "spy-hole",
            "chamber",
            "left",
            ("outside", "chamber"),
            width=0.1,
            height=0.1,
            count=None,
            z_foot=z_np + 0.5,
            members=(
                MemberSpec(2, None, (), None, None, None, None, None, None, None, None, None, ()),
            ),
        ),
        # Skipped cases: circular, missing height, unbounded z_foot, unbounded count, count=0
        _opening(
            "round-spy",
            "spy-hole",
            "chamber",
            "left",
            (),
            diameter=0.1,
            z_foot=z_np + 0.5,
            shape="circle",
        ),
        _opening("no-h", "spy-hole", "chamber", "left", (), width=0.1, z_foot=0.5),
        replace(
            _opening("unb-z", "spy-hole", "chamber", "left", (), width=0.1, height=0.1, z_foot=0.5),
            z_foot=Band(0.5, math.inf),
        ),
        replace(
            _opening(
                "unb-cnt", "spy-hole", "chamber", "left", (), width=0.1, height=0.1, z_foot=0.5
            ),
            count=Band(1.0, math.inf),
        ),
        _opening(
            "zero-cnt",
            "spy-hole",
            "chamber",
            "left",
            (),
            width=0.1,
            height=0.1,
            count=0.0,
            z_foot=0.5,
        ),
        _opening(
            "default-cnt",
            "spy-hole",
            "chamber",
            "left",
            (),
            width=0.05,
            height=0.05,
            count=None,
            z_foot=0.0,
        ),
    )
    sp_rich = replace(base, openings=rich_ops)
    flows = opening_two_way_flows(sp_rich, path, temps, prod)
    assert len(flows) == 4
    assert all(isinstance(f, OpeningTwoWayFlow) for f in flows)
    by_name = {f.name: f for f in flows}
    assert by_name["low-in"].regime == "inflow"
    assert by_name["low-in"].inflow_kg_s > 0.0
    assert by_name["low-in"].outflow_kg_s == 0.0
    assert by_name["default-cnt"].count == 1
    assert by_name["mid-door"].regime == "two-way"
    assert by_name["mid-door"].count == 2
    assert by_name["mid-door"].inflow_kg_s == pytest.approx(
        2.0 * by_name["mid-door"].flow.inflow_kg_s
    )
    assert by_name["mid-door"].outflow_kg_s == pytest.approx(
        2.0 * by_name["mid-door"].flow.outflow_kg_s
    )
    assert by_name["high-spy"].regime == "outflow"
    assert by_name["high-spy"].count == 2
    assert by_name["high-spy"].inflow_kg_s == 0.0
    assert by_name["high-spy"].outflow_kg_s > 0.0

    # Sequence[float] temps (primary non-aliased and full zones, plus mismatched length error)
    flows_uniform = opening_two_way_flows(sp_rich, path, {"chamber": 1300.0, "stack": 1300.0}, prod)
    flows_seq = opening_two_way_flows(sp_rich, path, [1300.0], prod)
    assert flows_seq[0].inflow_kg_s == pytest.approx(flows_uniform[0].inflow_kg_s)
    flows_full = opening_two_way_flows(sp_rich, path, [1300.0, 1300.0], prod)
    assert flows_full[0].inflow_kg_s == pytest.approx(flows_uniform[0].inflow_kg_s)
    with pytest.raises(HeatNotModelledError, match="expected"):
        opening_two_way_flows(sp_rich, path, [1300.0, 1200.0, 1100.0], prod)

    # Multi-chamber zone temperature lookup & fallback branches
    p_two = draft_path_from_spec(two_ch)
    t_two = {"chamber 1": 1200.0, "chamber 2": 1350.0, "stack": 1100.0}
    op_host_fb = _opening(
        "custom-host", "spy-hole", "nonexistent-host", "left", (), width=0.1, height=0.1, z_foot=0.5
    )
    op_in_ch2 = _opening(
        "ch2-spy", "spy-hole", "chamber-2", "left", (), width=0.1, height=0.1, z_foot=0.8
    )
    two_ch_ops = replace(two_ch, openings=(*two_ch.openings, op_host_fb, op_in_ch2))
    flows_two = opening_two_way_flows(two_ch_ops, p_two, t_two, prod)
    assert any(f.name == "ch2-spy" for f in flows_two)
    assert any(f.name == "custom-host" for f in flows_two)

    # Path with host key in temp_map and no "chamber" key
    host_path = dr.Path(
        (dr.inlet("in", 0.05), dr.column("c", "firebox", 3.0), dr.outlet("out", "firebox", 0.05)),
        fs.DEFAULT_AMBIENT_K,
    )
    flows_host = opening_two_way_flows(
        replace(
            base,
            openings=(
                _opening(
                    "fb-op", "stoke-hole", "firebox", "front", (), width=0.2, height=0.2, z_foot=0.1
                ),
                _opening(
                    "other-op", "spy-hole", "other", "front", (), width=0.1, height=0.1, z_foot=0.1
                ),
            ),
        ),
        host_path,
        {"firebox": 1250.0},
        prod,
    )
    assert len(flows_host) == 2

    # No neutral plane (empty path with no buoyancy crossing) -> returns ()
    empty_path = dr.Path((), fs.DEFAULT_AMBIENT_K)
    assert opening_two_way_flows(sp_rich, empty_path, {"chamber": 1200.0}, prod) == ()


def test_unlocked_draft_paths_singh_coal_bowen_mountain_and_hotchkiss() -> None:
    wood_f = gas.wood(0.12, 19e6)
    prod_w = gas.products(wood_f, 1.1, fs.DEFAULT_AMBIENT_K)

    # 1. singh-coal: 4 fireboxes with ash-pit-mouth + stoke-hole openings, exit-flues, and chimney
    singh_coal = load_spec(DEFAULT_DESIGN2_DIR / "singh-coal.yaml")
    p_sc = draft_path_from_spec(singh_coal)
    d_sc = dr.draw(p_sc, {"chamber": 1300.0, "stack": 1100.0}, prod_w)
    assert d_sc.air > 0.5
    assert len(d_sc.outflows) == 4  # stoke-holes sit above neutral plane when left open
    sc_tw = opening_two_way_flows(singh_coal, p_sc, {"chamber": 1300.0, "stack": 1100.0}, prod_w)
    assert len(sc_tw) >= 8

    # 2. bowen-mountain: 8 venturi burners firing into firebox pit via 8 burner-port holes
    bowen = load_spec(DEFAULT_DESIGN2_DIR / "bowen-mountain.yaml")
    p_bm = draft_path_from_spec(bowen)
    prod_g = gas.products(gas.propane(), 1.1, fs.DEFAULT_AMBIENT_K)
    d_bm = dr.draw(p_bm, {"firebox": 1350.0, "chamber": 1300.0, "stack": 1100.0}, prod_g)
    assert d_bm.air > 0.1
    assert any("firebox" in z for z in p_bm.zones)

    # 3. hotchkiss-raw-clay: 6-chamber climbing kiln with stoke-hole, slots 1..6, pipe chimney
    hotchkiss = load_spec(DEFAULT_DESIGN2_DIR / "hotchkiss-raw-clay.yaml")
    p_hk = draft_path_from_spec(hotchkiss)
    temps_hk = {f"chamber {k}": 1250.0 for k in range(1, 7)}
    temps_hk["stack"] = 1050.0
    d_hk = dr.draw(p_hk, temps_hk, prod_w)
    assert d_hk.air > 0.2
    assert "chimney.stack section_area" in p_hk.left_out

    # 4. bidai: air-opening succeeds even though stoking has unbounded z_foot
    bidai = load_spec(DEFAULT_DESIGN2_DIR / "bidai.yaml")
    p_bidai = draft_path_from_spec(bidai)
    d_bidai = dr.draw(
        p_bidai,
        {"chamber 1": 1200.0, "chamber 2": 1250.0, "chamber 3": 1300.0, "stack": 1100.0},
        prod_w,
    )
    assert d_bidai.air > 0.0


def test_crossing_vault_setting_and_edge_cases() -> None:
    from kilndesigner.v2.errors import NotModelledError as BaseNotModelledError
    from kilndesigner.v2.heat.setting import load_from_spec

    church = load_spec(DEFAULT_DESIGN2_DIR / "church-skaelskor.yaml")
    least = load_from_spec(church, end="least")
    nominal = load_from_spec(church, end="nominal")
    most = load_from_spec(church, end="most")
    assert 0.0 < least.mass < nominal.mass < most.mass
    assert least.hi[2] > 0.65
    assert nominal.hi[0] == pytest.approx(-nominal.lo[0])
    narrow = load_from_spec(church, end="nominal", wide=False)
    assert narrow.hi[2] < nominal.hi[2]

    # Along vault listed first gives identical crossing envelope and volume
    swapped = replace(church, roofs=(church.roofs[1], church.roofs[0]))
    assert load_from_spec(swapped).mass == pytest.approx(nominal.mass)

    # Parabolic crossing vaults (rise > 0.5 * span) and zero-rise flat crossing vaults
    base = _base_box_spec(
        "cross-para",
        length=1.0,
        width=1.0,
        height=0.5,
        firing=FiringSpec(("cross",), None, None, None, (), (), (), ()),
    )
    r_ac = replace(
        base.roofs[0],
        name="vault-ac",
        spans="across",
        crosses="vault-al",
        rise=_exact(0.7),
        z_crown=_exact(1.2),
    )
    r_al = replace(
        base.roofs[0],
        name="vault-al",
        spans="along",
        crosses=None,
        rise=_exact(0.7),
        z_crown=_exact(1.2),
    )
    para_spec = replace(base, roofs=(r_ac, r_al))
    para_ld = load_from_spec(para_spec)
    assert para_ld.mass > 0.0

    r_ac0 = replace(r_ac, rise=_exact(0.0), z_crown=_exact(0.5))
    r_al0 = replace(r_al, rise=_exact(0.0), z_crown=_exact(0.5))
    flat_cross = load_from_spec(replace(base, roofs=(r_ac0, r_al0)))
    assert flat_cross.hi[2] == pytest.approx(0.5 - 4.5 * 0.0254)

    # Crossing vault height too short for clearances -> BaseNotModelledError mentioning max_h
    low_ch = replace(base.chambers[0], z_top=_exact(0.05))
    low_r_ac = replace(r_ac, rise=_exact(0.02), z_crown=_exact(0.07))
    low_r_al = replace(r_al, rise=_exact(0.02), z_crown=_exact(0.07))
    with pytest.raises(BaseNotModelledError, match="no setting envelope fits"):
        load_from_spec(replace(base, chambers=(low_ch,), roofs=(low_r_ac, low_r_al)))

    # Crossing vaults on non-rectangle plan refused
    circ = _base_box_spec(
        "cross-circ",
        plan="circle",
        diameter=_exact(1.2),
        firing=FiringSpec(("cross",), None, None, None, (), (), (), ()),
    )
    with pytest.raises(BaseNotModelledError, match="rectangle plan"):
        load_from_spec(replace(circ, roofs=(r_ac, r_al)))

    # Invalid multi-roof combinations remain refused
    with pytest.raises(BaseNotModelledError, match="crossing roof"):
        load_from_spec(replace(base, roofs=(r_ac,)))
    with pytest.raises(BaseNotModelledError, match="crossing or multi-part"):
        load_from_spec(replace(base, roofs=(replace(r_ac, crosses=None), r_al)))
    with pytest.raises(BaseNotModelledError, match="crossing or multi-part"):
        load_from_spec(replace(base, roofs=(r_ac, replace(r_al, spans="across"))))
    with pytest.raises(BaseNotModelledError, match="crossing or multi-part"):
        load_from_spec(replace(base, roofs=(r_ac, r_al, replace(r_al, name="vault-3"))))


def test_stacked_floor_above_draft_path_miravet_and_edge_cases() -> None:
    wood_f = gas.wood(0.12, 19e6)
    prod_w = gas.products(wood_f, 1.1, fs.DEFAULT_AMBIENT_K)

    # 1. Real kiln miravet (vertically stacked sub-chamber -> chamber via floor-flues)
    miravet = load_spec(DEFAULT_DESIGN2_DIR / "miravet.yaml")
    p_mir = draft_path_from_spec(miravet)
    d_mir = dr.draw(p_mir, {"chamber 1": 1173.15, "chamber 2": 1273.15}, prod_w)
    assert d_mir.air > 0.2
    gaps_els = [e for e in p_mir.elements if e.kind == "fitting" and e.branches == 35]
    assert len(gaps_els) == 1
    up_group = next(e for e in p_mir.elements if e.kind == "parallel")
    col_by_branch = {b[1].name.split()[0]: b[0].rise for b in up_group.parts if len(b) >= 2}
    assert col_by_branch["main-flue"] == pytest.approx(2.7432)
    assert col_by_branch["corner-flues"] == pytest.approx(1.8288)
    assert isinstance(draft_path_from_spec(miravet, end="lo"), dr.Path)
    assert isinstance(draft_path_from_spec(miravet, end="hi"), dr.Path)

    # 2. Synthetic stacked kiln edge cases:
    # 2a. Circular lower chamber + roof lining floor_thickness (when upper.floor_thickness is None)
    #     + crown exit on domed roof with lining thickness
    two = _two_chamber_climbing_spec(climb=None)
    ch_low = replace(
        two.chambers[0],
        name="sub",
        plan="circle",
        length=None,
        width=None,
        diameter=_exact(1.5),
        z_floor=_exact(-1.5),
        floor_thickness=None,
    )
    ch_up = replace(
        two.chambers[1],
        name="upper",
        z_floor=_exact(0.0),
        floor_thickness=None,
        floor_below=("sub",),
    )
    rf_floor = replace(
        two.roofs[0],
        name="sub-roof",
        form="floor-above",
        over=("sub",),
        floor_of="upper",
        rise=None,
        linings=(_brick_lining("sub-floor", ("floor",), thick=0.25),),
    )
    rf_dome = replace(two.roofs[1], form="dome", over=("upper",), rise=_exact(0.4))
    op_in = _opening(
        "in", "mouth", "sub", "front", ("outside", "sub"), width=0.3, height=0.4, z_foot=-1.2
    )
    op_ff = _opening(
        "ff", "inlet-flue", "upper", "floor", ("sub", "upper"), width=0.1, height=0.1, count=12.0
    )
    op_ex = _opening(
        "ex", "exit-flue", "rf_dome", "crown", ("upper", "outside"), diameter=0.3, count=1.0
    )
    op_ex = replace(op_ex, host=rf_dome.name)
    stk = replace(
        two,
        id="synth-stack",
        name="Synth Stack",
        chambers=(ch_up, ch_low),
        roofs=(rf_floor, rf_dome),
        openings=(op_in, op_ff, op_ex),
        walls=(),
        flues=(),
        chimneys=(),
        firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
    )
    p_stk = draft_path_from_spec(stk)
    assert any(e.kind == "fitting" and e.branches == 12 for e in p_stk.elements)
    assert any("ex passage" in (sub.name if hasattr(sub, "name") else "") for sub in p_stk.elements)

    # 2b. Missing floor_thickness & lining (or missing width) falls back cleanly
    rf_floor_thinless = replace(rf_floor, linings=())
    p_nol = draft_path_from_spec(replace(stk, roofs=(rf_floor_thinless, rf_dome)))
    assert any(e.name == "flues 1-2 in" for e in p_nol.elements)

    base_lin = _brick_lining("sub-floor", ("floor",), thick=0.25)
    rf_floor_no_kt = replace(
        rf_floor,
        linings=(replace(base_lin, layers=(replace(base_lin.layers[0], thickness=None),)),),
    )
    rf_self_loop = replace(rf_floor, name="ignored-loop", over=("sub",), floor_of="sub")
    ch_low_no_area = replace(ch_low, plan="rectangle", diameter=None, length=None, width=None)
    p_no_area = draft_path_from_spec(
        replace(
            stk,
            chambers=(ch_up, ch_low_no_area),
            roofs=(rf_self_loop, rf_floor_no_kt, rf_dome),
        )
    )
    assert any(e.name == "flues 1-2 in" for e in p_no_area.elements)

    # 2c. Missing z_floor on stacked chamber raises HeatNotModelledError
    with pytest.raises(HeatNotModelledError, match="z_floor"):
        draft_path_from_spec(replace(stk, chambers=(ch_up, replace(ch_low, z_floor=None))))

    # 2d. Branching / non-linear / cyclic floor-above stacks raise HeatNotModelledError
    ch_mid = replace(ch_low, name="mid", z_floor=_exact(-0.7))
    rf_branch = replace(rf_floor, name="sub-roof-2", over=("mid",))
    with pytest.raises(HeatNotModelledError, match="branching floor-above"):
        draft_path_from_spec(
            replace(stk, chambers=(ch_up, ch_mid, ch_low), roofs=(rf_floor, rf_branch, rf_dome))
        )
    with pytest.raises(HeatNotModelledError, match="non-linear or mixed floor-above"):
        draft_path_from_spec(
            replace(stk, chambers=(ch_up, ch_mid, ch_low), roofs=(rf_floor, rf_dome))
        )
    rf_c1 = replace(rf_floor, name="c1", over=("sub",), floor_of="mid")
    rf_c2 = replace(rf_floor, name="c2", over=("mid",), floor_of="sub")
    with pytest.raises(HeatNotModelledError, match="non-linear or mixed floor-above"):
        draft_path_from_spec(
            replace(stk, chambers=(ch_up, ch_mid, ch_low), roofs=(rf_c1, rf_c2, rf_dome))
        )


def test_c3_separating_wall_nested_and_explicit_faces() -> None:
    wood_f = gas.wood(0.12, 19e6)
    prod_w = gas.products(wood_f, 1.1, fs.DEFAULT_AMBIENT_K)

    # 1. Real kenzan-muffle derives 0.0127 m separating wall from muffle.walls, then refuses
    #    honestly on muffle.z_floor (not on separating wall thickness).
    kenzan = load_spec(DEFAULT_DESIGN2_DIR / "kenzan-muffle.yaml")
    assert fs._between_thickness(  # pyright: ignore[reportPrivateUsage]
        kenzan, kenzan.chambers[0], kenzan.chambers[1], None, "point"
    ) == pytest.approx(0.0127)
    with pytest.raises(HeatNotModelledError, match=r"muffle\.z_floor"):
        draft_path_from_spec(kenzan)

    # 2. Honest refusals stay intact on fireworks-edmonton ("all" wall), fujiwara-bizen,
    #    kyoto-climbing, suzuki-kyoto, and kahler-salt (unbounded [-inf, 0.2286] flue width).
    for kid, pattern in (
        ("fireworks-edmonton.yaml", "separating wall thickness"),
        ("fujiwara-bizen.yaml", "separating wall thickness"),
        ("kyoto-climbing.yaml", "separating wall thickness"),
        ("suzuki-kyoto.yaml", "separating wall thickness"),
        ("kahler-salt.yaml", r"unbounded band \[-inf, 0\.2286\]"),
    ):
        sp = load_spec(DEFAULT_DESIGN2_DIR / kid)
        with pytest.raises(HeatNotModelledError, match=pattern):
            draft_path_from_spec(sp)

    # 3. Synthetic nested muffle kiln (both circular "wall" and rectangular "sides" fallback, plus
    #    reversed chamber order ch_a within ch_b, and missing inner wall thickness refusal).
    outer = ChamberSpec(
        name="outer",
        plan="circle",
        length=None,
        width=None,
        diameter=_exact(0.9),
        sides=None,
        x_from=None,
        x_centre=_exact(0.0),
        y_centre=_exact(0.0),
        z_floor=_exact(0.0),
        z_top=_exact(1.0),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact(0.1),
        floor_below=("ground",),
        walls=(_brick_lining("wall", ("wall",), thick=0.1143),),
        within=(),
        holds="fire",
        volume=None,
        floor_lining=_brick_lining("floor", ("floor",), thick=0.1),
    )
    muffle_circ = ChamberSpec(
        name="muffle",
        plan="circle",
        length=None,
        width=None,
        diameter=_exact(0.5),
        sides=None,
        x_from=None,
        x_centre=_exact(0.0),
        y_centre=_exact(0.0),
        z_floor=_exact(0.2),
        z_top=_exact(0.9),
        stations=(),
        floor_surface="flat",
        floor_thickness=None,
        floor_below=(),
        walls=(_brick_lining("wall", ("wall",), thick=0.0127),),
        within=("outer",),
        holds="ware",
        volume=None,
    )
    rf_outer = RoofSpec(
        "top",
        ("outer",),
        "open",
        None,
        None,
        None,
        (),
        None,
        None,
        None,
        None,
        None,
        (),
        None,
    )
    rf_muffle = replace(rf_outer, name="lid", over=("muffle",), form="flat")
    muffle_spec = KilnSpec(
        id="synth-muffle",
        name="Synthetic Muffle",
        mode="user",
        climb=None,
        chambers=(outer, muffle_circ),
        roofs=(rf_outer, rf_muffle),
        walls=(),
        fireboxes=(),
        openings=(
            _opening("in", "mouth", "outer", "front", ("outside", "outer"), width=0.2, height=0.2),
            _opening(
                "ex", "exit-flue", "muffle", "roof", ("muffle", "outside"), diameter=0.15, count=1.0
            ),
        ),
        bag_walls=(),
        flues=(),
        chimneys=(),
        dampers=(),
        restraints=(),
        fuels=(FuelSpec("w", "wood", ("outer",), _exact(0.12), _exact(19e6), None, None),),
        burners=(),
        elements=(),
        oil_drips=(),
        firing=FiringSpec(("up", "muffle"), None, None, None, (), (), (), ()),
        missing=(),
    )
    p_muf = draft_path_from_spec(muffle_spec)
    assert dr.draw(p_muf, {"chamber 1": 1200.0, "chamber 2": 1100.0}, prod_w).air > 0.0

    # Rectangular nested muffle ("sides" faces -> fallback loop over inner.walls) and reverse order
    muffle_rect = replace(
        muffle_circ,
        plan="rectangle",
        diameter=None,
        length=_exact(0.5),
        width=_exact(0.5),
        walls=(_brick_lining("sides", ("left", "right"), thick=0.0254),),
    )
    assert fs._between_thickness(  # pyright: ignore[reportPrivateUsage]
        muffle_spec, outer, muffle_rect, None, "point"
    ) == pytest.approx(0.0254)
    assert fs._between_thickness(  # pyright: ignore[reportPrivateUsage]
        muffle_spec, muffle_rect, outer, None, "point"
    ) == pytest.approx(0.0254)
    muffle_no_thick = replace(
        muffle_rect,
        walls=(
            replace(
                muffle_rect.walls[0],
                total_thickness=None,
                layers=(replace(muffle_rect.walls[0].layers[0], thickness=None),),
            ),
        ),
    )
    with pytest.raises(HeatNotModelledError, match="separating wall thickness"):
        fs._between_thickness(  # pyright: ignore[reportPrivateUsage]
            muffle_spec, outer, muffle_no_thick, None, "point"
        )

    # 4. Explicit "back" / "front" wall face thicknesses (without guessing "all")
    two = _two_chamber_climbing_spec(climb=None, with_flues=True)
    ch1_back = replace(
        two.chambers[0],
        walls=(_brick_lining("back-w", ("back",), thick=0.1143),),
    )
    ch2_no_x = replace(
        two.chambers[1],
        x_from=None,
        walls=(_brick_lining("sides-w", ("left", "right"), thick=0.2),),
    )
    ch2_front = replace(ch2_no_x, walls=(_brick_lining("front-w", ("front",), thick=0.15),))
    sp_back_only = replace(two, chambers=(ch1_back, ch2_no_x), walls=())
    assert fs._between_thickness(  # pyright: ignore[reportPrivateUsage]
        sp_back_only, ch1_back, ch2_no_x, None, "point"
    ) == pytest.approx(0.1143)
    assert (
        dr.draw(
            draft_path_from_spec(sp_back_only),
            {"firebox": 1000.0, "chamber 1": 1200.0, "chamber 2": 1300.0, "stack": 1100.0},
            prod_w,
        ).air
        > 0.0
    )

    sp_front_only = replace(two, chambers=(two.chambers[0], ch2_front), walls=())
    assert fs._between_thickness(  # pyright: ignore[reportPrivateUsage]
        sp_front_only, two.chambers[0], ch2_front, None, "point"
    ) == pytest.approx(0.15)

    # Both explicit back and front: summed when bw is None, single shared wall when bw is present
    assert fs._between_thickness(  # pyright: ignore[reportPrivateUsage]
        sp_back_only, ch1_back, ch2_front, None, "point"
    ) == pytest.approx(0.1143 + 0.15)
    bw_empty = replace(
        two.walls[0],
        thickness=None,
        lining=replace(
            two.walls[0].lining,
            total_thickness=None,
            layers=(replace(two.walls[0].lining.layers[0], thickness=None),),
        ),
    )
    assert fs._between_thickness(  # pyright: ignore[reportPrivateUsage]
        sp_back_only, ch1_back, ch2_front, bw_empty, "point"
    ) == pytest.approx(0.1143)


def test_c3_burner_port_aggregation_and_gas_override() -> None:
    # 1. Real olsen-kit-16, olsen-kit-50, olsen-kit-100 derive parallel burner-port intake counts
    for kid, exp_point, exp_lo, exp_hi in (
        ("olsen-kit-16.yaml", 8, 8, 9),
        ("olsen-kit-50.yaml", 16, 15, 18),
        ("olsen-kit-100.yaml", 20, 20, 20),
    ):
        sp = load_spec(DEFAULT_DESIGN2_DIR / kid)
        ports = [op for op in sp.openings if op.role == "burner-port"]
        ends: tuple[tuple[Literal["lo", "point", "hi"], int], ...] = (
            ("point", exp_point),
            ("lo", exp_lo),
            ("hi", exp_hi),
        )
        for end, exp_n in ends:
            els, errs = fs._intake_branches(  # pyright: ignore[reportPrivateUsage]
                sp, ports, sp.chambers[0], "chamber", 0.0, end
            )
            assert errs == []
            assert len(els) == 2
            assert els[0].kind == "inlet"
            assert els[0].branches == exp_n
            assert els[1].kind == "duct"
            assert els[1].branches == exp_n
            assert els[1].length == pytest.approx(
                {"point": 4.75 * IN, "lo": 4.5 * IN, "hi": 5.0 * IN}[end]
            )
        # draft_path_from_spec resolves total_area exit cleanly and draws positive buoyancy
        p_kit = draft_path_from_spec(sp)
        prod_kit = gas.products(gas.propane(), 1.1, fs.DEFAULT_AMBIENT_K)
        assert dr.draw(p_kit, {"chamber": 1350.0}, prod_kit).air > 0.0

    # 2. End-to-end draft_path_from_spec when exit count is bounded (olsen-kit-100 with 2 exits)
    o100 = load_spec(DEFAULT_DESIGN2_DIR / "olsen-kit-100.yaml")
    fixed_exits = tuple(
        replace(op, count=_exact(2.0)) if op.role == "exit-flue" else op for op in o100.openings
    )
    p100 = draft_path_from_spec(replace(o100, openings=fixed_exits))
    prod_g = gas.products(gas.propane(), 1.1, fs.DEFAULT_AMBIENT_K)
    assert dr.draw(p100, {"chamber": 1350.0}, prod_g).air > 0.1

    # 3. Edge cases for _aggregate_burner_ports:
    #    - single port opening, BurnersSpec.fires=None matched via b.ports, z_foot column,
    #      and mouth_scale < 1.0
    p_single = _opening(
        "bp1",
        "burner-port",
        "chamber",
        "floor",
        ("outside", "chamber"),
        diameter=0.06,
        count=None,
        z_foot=-0.1,
        shape="circle",
    )
    sp_single = _base_box_spec(
        "synth-bp",
        roof_form="flat",
        roof_rise=0.0,
        burners=(BurnersSpec("b", None, "venturi", _exact(6.0), None, None, ("bp1",), "g", None),),
        fuels=(FuelSpec("g", "propane", ("chamber",), None, None, None, None),),
        openings=(
            p_single,
            _opening(
                "ex", "exit-flue", "roof", "crown", ("chamber", "outside"), area=0.04, count=1.0
            ),
        ),
        firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
    )
    p_scaled = draft_path_from_spec(sp_single, stage=0, mouth_open=0.5)
    assert p_scaled.elements[0].branches == 6
    assert p_scaled.elements[0].k > 0.5
    raw_els, raw_errs = fs._intake_branches(  # pyright: ignore[reportPrivateUsage]
        sp_single, [p_single], sp_single.chambers[0], "chamber", 0.0, "point"
    )
    assert raw_errs == []
    assert any(e.kind == "column" and "bp1 to chamber" in e.name for e in raw_els)
    assert sum(e.rise for e in p_scaled.elements if e.kind == "column") == pytest.approx(0.97)

    #    - Differing port dimensions across walls -> honest refusal
    p_diff = _opening(
        "bp2",
        "burner-port",
        "chamber",
        "floor",
        ("outside", "chamber"),
        diameter=0.09,
        count=None,
        shape="circle",
    )
    with pytest.raises(HeatNotModelledError, match="differ across openings"):
        draft_path_from_spec(replace(sp_single, openings=(p_single, p_diff, sp_single.openings[1])))

    #    - Unsized port -> honest refusal
    p_unsized = replace(p_single, diameter=None, width=None, height=None, area=None)
    with pytest.raises(HeatNotModelledError, match="width/height/diameter/area missing"):
        draft_path_from_spec(replace(sp_single, openings=(p_unsized, sp_single.openings[1])))

    #    - Missing, unbounded, or <= 0 BurnersSpec.count -> honest refusal
    for bad_cnt in (None, Band(4.0, math.inf), _exact(0.0)):
        bad_b = (replace(sp_single.burners[0], count=bad_cnt),)
        with pytest.raises(HeatNotModelledError, match="count"):
            draft_path_from_spec(replace(sp_single, burners=bad_b))

    #    - BurnersSpec not targeting chamber, host mismatch, mixed counted/uncounted, unbounded z
    no_target_b = (replace(sp_single.burners[0], fires="other", ports=()),)
    with pytest.raises(HeatNotModelledError, match="front air intake"):
        draft_path_from_spec(replace(sp_single, burners=no_target_b))

    bad_host_op = replace(p_single, host="other-part", joins=("other-part", "chamber"))
    els_h, errs_h = fs._intake_branches(  # pyright: ignore[reportPrivateUsage]
        sp_single, [bad_host_op], sp_single.chambers[0], "chamber", 0.0, "point"
    )
    assert els_h == []
    assert errs_h

    p_counted = replace(p_single, name="bp_cnt", count=_exact(2.0))
    els_mix, errs_mix = fs._intake_branches(  # pyright: ignore[reportPrivateUsage]
        sp_single, [p_single, p_counted], sp_single.chambers[0], "chamber", 0.0, "point"
    )
    assert len(els_mix) == 3
    assert errs_mix  # counted succeeds, uncounted refuses

    p_unb_z = replace(p_single, z_foot=Band(0.0, math.inf))
    with pytest.raises(HeatNotModelledError, match="unbounded band"):
        draft_path_from_spec(replace(sp_single, openings=(p_unb_z, sp_single.openings[1])))

    # 4. fuel_from_spec explicit gas.Fuel override on open-gas burner kilns & mismatch refusals
    kahler = load_spec(DEFAULT_DESIGN2_DIR / "kahler-salt.yaml")
    with pytest.raises(HeatNotModelledError, match="gas fuel kind"):
        fuel_from_spec(kahler)
    assert fuel_from_spec(kahler, gas.propane()).species == "C3H8"
    assert fuel_from_spec(kahler, gas.natural_gas()).species == "CH4"
    with pytest.raises(HeatNotModelledError, match="spec burns gas, the fuel given is wood"):
        fuel_from_spec(kahler, gas.wood(0.12, 19e6))

    assert fuel_from_spec(sp_single, gas.propane()).species == "C3H8"
    with pytest.raises(HeatNotModelledError, match="spec burns propane"):
        fuel_from_spec(sp_single, gas.natural_gas())
    with pytest.raises(HeatNotModelledError, match="spec burns propane, the fuel given is wood"):
        fuel_from_spec(sp_single, gas.wood(0.12, 19e6))

    # 5. Additional branch coverage: op.area summary, unplaced patches missing z_foot,
    #    multi-chamber z_floor=None fallback, op.face=None thickness, sloped length missing
    op_area = _opening(
        "a_op", "air-inlet", "chamber", "front", ("outside", "chamber"), area=0.04, count=1.0
    )
    op_no_z_front = _opening(
        "nz_f", "door", "chamber", "front", ("outside", "chamber"), width=0.2, height=0.2, count=1.0
    )
    op_no_z_left = _opening(
        "nz_l", "door", "chamber", "left", ("outside", "chamber"), width=0.2, height=0.2, count=1.0
    )
    cav_extra = cavity_from_spec(
        replace(sp_single, openings=(op_area, op_no_z_front, op_no_z_left))
    )
    assert cav_extra.openings[0].area_each == pytest.approx(0.04)
    assert "nz_f" in cav_extra.unplaced_openings
    assert "nz_l" in cav_extra.unplaced_openings
    assert (
        fs._known_face_thickness(  # pyright: ignore[reportPrivateUsage]
            sp_single, sp_single.chambers[0], None, "point"
        )
        is None
    )
    assert (
        fs._chamber_floor_z(  # pyright: ignore[reportPrivateUsage]
            replace(sp_single, chambers=(replace(sp_single.chambers[0], z_floor=None),)),
            0,
            0.0,
            0.0,
            0.0,
            "point",
        )
        == 0.0
    )
    with pytest.raises(HeatNotModelledError, match="sloped tube length"):
        draft_path_from_spec(
            replace(
                sp_single,
                climb=_exact(0.2),
                chambers=(replace(sp_single.chambers[0], length=None),),
            )
        )


def _line_seg(name: str, x0: float, y0: float, x1: float, y1: float) -> OutlineSegmentSpec:
    return OutlineSegmentSpec(
        name, "line", _exact(x0), _exact(y0), None, _exact(x1), _exact(y1), None, None, None
    )


def test_d1_geometry_summary_parity_and_branches() -> None:
    # 1. Real reference kilns: church-skaelskor, la-borne, kannofen, fujiwara-bizen succeed;
    #    conrad-teardrop still refuses honestly.
    for kid in ("church-skaelskor.yaml", "la-borne.yaml", "kannofen.yaml", "fujiwara-bizen.yaml"):
        sp = load_spec(DEFAULT_DESIGN2_DIR / kid)
        geom = geometry_summary_from_spec(sp)
        assert geom.floor_area > 0.0
        assert math.isfinite(geom.floor_area)
        assert geom.volume > 0.0
        assert math.isfinite(geom.volume)
        assert geom.height > 0.0
        assert math.isfinite(geom.height)
        assert geom.roof_rise > 0.0
        assert math.isfinite(geom.roof_rise)

    fuji = load_spec(DEFAULT_DESIGN2_DIR / "fujiwara-bizen.yaml")
    assert geometry_summary_from_spec(fuji) == geometry_summary_from_spec(fuji, "chamber-1")

    conrad = load_spec(DEFAULT_DESIGN2_DIR / "conrad-teardrop.yaml")
    with pytest.raises(HeatNotModelledError, match="radius: missing"):
        geometry_summary_from_spec(conrad)

    # 2. Outline plans: rectangle, lens (outward arcs), concave (inward arc), single full circle,
    #    plan=None with outline present, cavity refusal, and outline error branches.
    base = _base_box_spec("outline-box", roof_form="flat", roof_rise=None, height=1.0)
    rect_segs = (
        _line_seg("front", -1.0, -0.5, 1.0, -0.5),
        _line_seg("right", 1.0, -0.5, 1.0, 0.5),
        _line_seg("back", 1.0, 0.5, -1.0, 0.5),
        _line_seg("left", -1.0, 0.5, -1.0, -0.5),
    )
    out_none_plan = replace(
        base,
        chambers=(
            replace(base.chambers[0], plan=None, length=None, width=None, outline=rect_segs),
        ),
    )
    g_out = geometry_summary_from_spec(out_none_plan)
    assert g_out.plan == "outline"
    assert g_out.floor_area == pytest.approx(2.0)
    assert g_out.volume == pytest.approx(2.0)
    with pytest.raises(HeatNotModelledError, match="outline chamber is not built"):
        cavity_from_spec(out_none_plan)

    concave_segs = (
        _line_seg("bottom", -1.0, -1.0, 1.0, -1.0),
        _line_seg("right", 1.0, -1.0, 1.0, 1.0),
        OutlineSegmentSpec(
            "top",
            "arc",
            _exact(1.0),
            _exact(1.0),
            None,
            _exact(-1.0),
            _exact(1.0),
            None,
            _exact(1.5),
            "in",
        ),
        _line_seg("left", -1.0, 1.0, -1.0, -1.0),
    )
    g_conc = geometry_summary_from_spec(
        replace(base, chambers=(replace(base.chambers[0], plan="outline", outline=concave_segs),))
    )
    assert g_conc.floor_area < 4.0

    circle_seg = (
        OutlineSegmentSpec(
            "c1",
            "arc",
            _exact(0.0),
            _exact(0.0),
            None,
            _exact(0.0),
            _exact(0.0),
            None,
            _exact(1.0),
            "out",
        ),
    )
    g_circ = geometry_summary_from_spec(
        replace(base, chambers=(replace(base.chambers[0], plan="outline", outline=circle_seg),))
    )
    assert g_circ.floor_area == pytest.approx(math.pi, rel=1e-6)

    with pytest.raises(HeatNotModelledError, match="outline is missing"):
        geometry_summary_from_spec(
            replace(base, chambers=(replace(base.chambers[0], plan="outline", outline=()),))
        )
    with pytest.raises(HeatNotModelledError, match="must be positive"):
        geometry_summary_from_spec(
            replace(
                base,
                chambers=(
                    replace(
                        base.chambers[0],
                        plan="outline",
                        outline=(replace(circle_seg[0], radius=_exact(0.0)),),
                    ),
                ),
            )
        )
    small_arc = OutlineSegmentSpec(
        "bad",
        "arc",
        _exact(0.0),
        _exact(0.0),
        None,
        _exact(2.0),
        _exact(0.0),
        None,
        _exact(0.5),
        "out",
    )
    with pytest.raises(HeatNotModelledError, match="under half its chord"):
        geometry_summary_from_spec(
            replace(
                base,
                chambers=(replace(base.chambers[0], plan="outline", outline=(small_arc,)),),
            )
        )
    with pytest.raises(HeatNotModelledError, match="unsupported outline segment shape"):
        geometry_summary_from_spec(
            replace(
                base,
                chambers=(
                    replace(
                        base.chambers[0],
                        plan="outline",
                        outline=(replace(rect_segs[0], shape="spline"),),
                    ),
                ),
            )
        )
    with pytest.raises(HeatNotModelledError, match="invalid outline"):
        geometry_summary_from_spec(
            replace(
                base,
                chambers=(
                    replace(
                        base.chambers[0],
                        plan="outline",
                        outline=(rect_segs[0], rect_segs[1]),
                    ),
                ),
            )
        )

    # 3. Station-defined roofs: arithmetic mean (no x), skipped incomplete/unbounded stations,
    #    top-level z_top + station z_crown, and negative height/rise refusal.
    mixed_stations = (
        RoofStationSpec(
            "ok",
            None,
            None,
            (SpringingSpec("l", "left", None), SpringingSpec("r", "right", _exact(0.9))),
            _exact(0.2),
            None,
            None,
            None,
            None,
        ),
        RoofStationSpec(
            "unbounded-sp",
            _exact(1.0),
            None,
            (SpringingSpec("l", "left", Band(0.5, math.inf, None)),),
            _exact(0.2),
            None,
            None,
            None,
            None,
        ),
        RoofStationSpec(
            "no-crown-or-rise",
            _exact(2.0),
            None,
            (SpringingSpec("l", "left", _exact(0.9)),),
            None,
            None,
            None,
            None,
            None,
        ),
    )
    vault_b = _base_box_spec("st-box", roof_form="vault", roof_rise=0.2)
    rf_mixed = replace(
        vault_b.roofs[0], springings=(), rise=None, z_crown=None, stations=mixed_stations
    )
    g_st = geometry_summary_from_spec(replace(vault_b, roofs=(rf_mixed,)))
    assert g_st.height == pytest.approx(0.9)
    assert g_st.roof_rise == pytest.approx(0.2)

    rf_st_rise = replace(
        vault_b.roofs[0],
        springings=(),
        rise=None,
        z_crown=None,
        stations=(
            RoofStationSpec("a", None, None, (), None, _exact(1.1), None, None, None),
            RoofStationSpec("b", None, None, (), None, _exact(1.3), None, None, None),
        ),
    )
    g_st_rise = geometry_summary_from_spec(
        replace(
            vault_b,
            chambers=(replace(vault_b.chambers[0], z_top=_exact(0.9)),),
            roofs=(rf_st_rise,),
        )
    )
    assert g_st_rise.roof_rise == pytest.approx(0.3)

    rf_neg_st = replace(
        vault_b.roofs[0],
        springings=(),
        rise=None,
        z_crown=None,
        stations=(
            RoofStationSpec(
                "neg",
                _exact(0.0),
                None,
                (SpringingSpec("l", "left", _exact(1.0)),),
                None,
                _exact(0.8),
                None,
                None,
                None,
            ),
        ),
    )
    with pytest.raises(HeatNotModelledError, match="non-negative"):
        geometry_summary_from_spec(replace(vault_b, roofs=(rf_neg_st,)))

    rf_unusable_st = replace(
        vault_b.roofs[0],
        springings=(),
        rise=None,
        z_crown=None,
        stations=(mixed_stations[2],),
    )
    with pytest.raises(HeatNotModelledError, match="roof rise is not given"):
        geometry_summary_from_spec(replace(vault_b, roofs=(rf_unusable_st,)))

    # 4. Crossing vaults: parabolic & zero-rise, reverse order, and error branches.
    rf_ac = replace(vault_b.roofs[0], name="r_ac", spans="across", crosses="r_al", rise=_exact(0.6))
    rf_al = replace(vault_b.roofs[0], name="r_al", spans="along", crosses=None, rise=_exact(0.0))
    g_cross_rev = geometry_summary_from_spec(replace(vault_b, roofs=(rf_al, rf_ac)))
    assert g_cross_rev.roof_form == "crossing"
    assert g_cross_rev.roof_rise == pytest.approx(0.6)

    with pytest.raises(HeatNotModelledError, match="crossing or multi-part roofs"):
        geometry_summary_from_spec(replace(vault_b, roofs=(rf_ac, replace(rf_al, form="dome"))))
    with pytest.raises(HeatNotModelledError, match="crossing vaults require a rectangle plan"):
        geometry_summary_from_spec(
            replace(
                vault_b,
                chambers=(
                    replace(
                        vault_b.chambers[0],
                        plan="oval",
                        length=_exact(1.0),
                        width=_exact(0.8),
                    ),
                ),
                roofs=(rf_ac, rf_al),
            )
        )

    # 5. _default_ware_chamber fallbacks
    default_ware = getattr(fs, "_default_ware_chamber")  # noqa: B009
    with pytest.raises(HeatNotModelledError, match="no chambers"):
        default_ware(replace(vault_b, chambers=()))
    assert default_ware(vault_b) is vault_b.chambers[0]
    ch0_none = replace(vault_b.chambers[0], name="fb", holds="ware-and-fire", z_floor=None)
    ch1_nested = replace(vault_b.chambers[0], name="nested", holds="ware", within=("flue",))
    nested_sp = replace(
        vault_b,
        chambers=(ch0_none, ch1_nested),
        roofs=(replace(vault_b.roofs[0], over=("nested",)),),
    )
    assert geometry_summary_from_spec(nested_sp).chamber_name == "nested"

    ch1_fire = replace(vault_b.chambers[0], name="aux", holds="fire", z_floor=_exact(0.0))
    no_ware_sp = replace(
        vault_b,
        chambers=(ch0_none, ch1_fire),
        roofs=(replace(vault_b.roofs[0], over=("fb",)),),
    )
    with pytest.raises(HeatNotModelledError, match=r"fb\.z_floor"):
        geometry_summary_from_spec(no_ware_sp)

    ch0_fire = replace(vault_b.chambers[0], name="f0", holds="fire", z_floor=None)
    all_fire = replace(vault_b, chambers=(ch0_fire, ch1_fire))
    assert default_ware(all_fire).name == "f0"


def test_d1_dual_fuel_rated_burner_library_and_total_area_openings() -> None:
    from kilndesigner.units import Q_, si

    # 1. Dual-fuel bowen-mountain opt-in selection
    bowen = load_spec(DEFAULT_DESIGN2_DIR / "bowen-mountain.yaml")
    with pytest.raises(HeatNotModelledError, match="one kind of heat"):
        fuel_from_spec(bowen)
    assert fuel_from_spec(bowen, gas.propane()).species == "C3H8"
    assert fuel_from_spec(bowen, gas.natural_gas()).species == "CH4"
    assert fuel_from_spec(bowen, gas.wood(0.12, 19.0e6)).kind == "wood"
    assert fuel_from_spec(bowen, Wood(0.12, 19.0e6, "test")).moisture == pytest.approx(0.12)
    with pytest.raises(HeatNotModelledError, match="dual-fuel fire cannot use"):
        fuel_from_spec(bowen, gas.ELECTRIC)
    with pytest.raises(HeatNotModelledError, match="one kind of heat"):
        fuel_from_spec(bowen, "not-a-fuel")

    # Constrained dual-fuel spec: burners + firebox + explicit wood/propane fuels
    dual_base = _base_box_spec(
        "dual",
        fuels=(
            FuelSpec("g", "propane", ("chamber",), None, None, None, None),
            FuelSpec("w", "wood", ("chamber",), None, None, None, None),
        ),
        burners=(BurnersSpec("b", "chamber", "venturi", _exact(2.0), None, None, (), "g", None),),
        fireboxes=(
            FireboxSpec(
                "fb",
                ("chamber",),
                "main",
                "outside",
                None,
                (),
                "along",
                ("front",),
                _exact(0.4),
                _exact(0.4),
                None,
                _exact(0.4),
                None,
                None,
                None,
                _exact(0.0),
                _exact(0.4),
                None,
                None,
                None,
                (),
            ),
        ),
    )
    coal_f = gas.solid("coal", "coal", (0.72, 0.05, 0.12, 0.01, 0.01, 0.09), 0.05, 25e6, "t")
    assert fuel_from_spec(dual_base, gas.propane()).species == "C3H8"
    assert fuel_from_spec(dual_base, gas.wood(0.12, 19.0e6)).kind == "wood"
    with pytest.raises(HeatNotModelledError, match="spec burns wood"):
        fuel_from_spec(dual_base, coal_f)
    dual_coal = replace(
        dual_base, fuels=(FuelSpec("c", "coal", ("chamber",), None, None, None, None),)
    )
    with pytest.raises(HeatNotModelledError, match="spec burns coal"):
        fuel_from_spec(dual_coal, Wood(0.12, 19.0e6, "test"))

    # 2. rated_fuel_from_spec library burner lookup (GACO MR750 & Ransome B1)
    def make_burner_spec(
        model: str | None, pressure_pa: float | None, count: float | None = 2.0
    ) -> KilnSpec:
        return _base_box_spec(
            "lib-burner",
            burners=(
                BurnersSpec(
                    "b",
                    "chamber",
                    "venturi",
                    _exact(count) if count is not None else None,
                    None,
                    _exact(pressure_pa) if pressure_pa is not None else None,
                    (),
                    "g",
                    model,
                ),
            ),
        )

    p_8wc = float(si(Q_(8.0, "inch_H2O"), "Pa"))
    p_12wc = float(si(Q_(12.0, "inch_H2O"), "Pa"))
    p_5psi = float(si(Q_(5.0, "psi"), "Pa"))
    p_30psi = float(si(Q_(30.0, "psi"), "Pa"))

    ng = gas.natural_gas()
    pr = gas.propane()
    sp_ng_8 = make_burner_spec("GACO MR750", p_8wc)
    expected_ng = 2.0 * float(si(Q_(75_000.0, "BTU/hr"), "W")) / ng.hhv
    assert rated_fuel_from_spec(sp_ng_8, ng) == pytest.approx(expected_ng, rel=1e-5)

    sp_pr_5 = make_burner_spec("GACO MR750", p_5psi)
    expected_pr = 2.0 * float(si(Q_(121_570.0, "BTU/hr"), "W")) / pr.hhv
    assert rated_fuel_from_spec(sp_pr_5, pr) == pytest.approx(expected_pr)

    # Honest None returns: unknown model, out-of-range pressure, NG > 11 in. w.c.,
    # burner without NG rating, missing pressure/model/count, non-gas / unknown gas species
    assert rated_fuel_from_spec(make_burner_spec("NO-SUCH-MODEL", p_8wc), ng) is None
    assert rated_fuel_from_spec(make_burner_spec("GACO MR750", p_8wc), pr) is None
    assert rated_fuel_from_spec(make_burner_spec("GACO MR750", p_30psi), pr) is None
    assert rated_fuel_from_spec(make_burner_spec("GACO MR750", p_12wc), ng) is None
    assert rated_fuel_from_spec(make_burner_spec("Ransome B1", p_8wc), ng) is None
    assert rated_fuel_from_spec(make_burner_spec("GACO MR750", None), ng) is None
    assert rated_fuel_from_spec(make_burner_spec(None, p_8wc), ng) is None
    assert rated_fuel_from_spec(make_burner_spec("GACO MR750", p_8wc, count=None), ng) is None
    assert rated_fuel_from_spec(sp_ng_8, gas.wood(0.12, 19.0e6)) is None
    assert rated_fuel_from_spec(sp_ng_8, replace(pr, species="C4H10")) is None

    # 3. _opening_dims count=None + total_area > 0 & <= 0 refusal
    op_ta = OpeningSpec(
        "ex",
        "exit-flue",
        (),
        "roof",
        "crown",
        ("chamber", "outside"),
        "rectangle",
        None,
        None,
        None,
        None,
        None,
        _exact(0.04),
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        (),
    )
    sp_ta = _base_box_spec(
        "ta-box",
        roof_form="vault",
        roof_rise=0.15,
        openings=(
            _opening(
                "in", "air-inlet", "chamber", "front", ("outside", "chamber"), area=0.04, count=1.0
            ),
            op_ta,
        ),
        firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
    )
    p_ta = draft_path_from_spec(sp_ta)
    assert dr.draw(p_ta, {"chamber": 1300.0}, gas.products(pr, 1.1, fs.DEFAULT_AMBIENT_K)).air > 0.0

    with pytest.raises(HeatNotModelledError, match="must be positive"):
        fs._opening_dims(  # pyright: ignore[reportPrivateUsage]
            sp_ta, replace(op_ta, total_area=_exact(0.0)), "point"
        )

    # 4. Closed loading doors vs open doors and flame-mouth patches in heat_model_from_spec
    from kilndesigner.v2.spec import StateSpec as _StateSpec

    load_box = Load(8.0, (-0.15, -0.15, 0.05), (0.15, 0.15, 0.35), 0.9, "door test")
    closed_door = OpeningSpec(
        "door",
        "door",
        (),
        "chamber",
        "front",
        ("outside", "chamber"),
        "rectangle",
        _exact(0.4),
        _exact(0.5),
        None,
        None,
        None,
        None,
        _exact(1.0),
        None,
        _exact(0.0),
        None,
        "foot",
        _exact(0.0),
        None,
        None,
        (),
    )
    also_inlet_door = replace(closed_door, name="door-inlet", also=("air-inlet",))
    mouth_op = replace(
        closed_door,
        name="fire-mouth",
        role="mouth",
        face="back",
        width=_exact(0.2),
        height=_exact(0.2),
    )
    open_state_door = replace(
        closed_door,
        name="door-open",
        states=(_StateSpec("preheat", None, _exact(1.0), None),),
    )
    sp_doors = _base_box_spec(
        "doors-box",
        length=1.0,
        width=0.9,
        height=0.8,
        roof_form="vault",
        roof_rise=0.15,
        fuels=(FuelSpec("p", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", _exact(2.0), _exact(20000.0), None, (), "p", None
            ),
        ),
        openings=(closed_door, mouth_op),
        firing=FiringSpec(
            ("cross",),
            None,
            None,
            None,
            (TargetSpec("top", "chamber", "10", None, True),),
            (),
            (),
            (),
        ),
    )
    m_doors = heat_model_from_spec(sp_doors, load_box, n_rays=1_000, seed=7)
    assert all(o.name != "door" for o in m_doors.openings)
    assert any(o.name == "fire-mouth" and o.kind == "flame" for o in m_doors.openings)

    m_open_door = heat_model_from_spec(
        replace(sp_doors, openings=(open_state_door,)), load_box, n_rays=1_000, seed=8
    )
    assert any(o.name == "door-open" and o.kind == "room" for o in m_open_door.openings)

    m_also_door = heat_model_from_spec(
        replace(sp_doors, openings=(also_inlet_door,)), load_box, n_rays=1_000, seed=9
    )
    assert any(o.name == "door-inlet" and o.kind == "room" for o in m_also_door.openings)
