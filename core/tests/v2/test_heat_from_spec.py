"""Tests for V2-2 direct ``KilnSpec`` -> ``v2/heat`` adapter (``from_spec.py``)."""

from __future__ import annotations

import ast
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat import from_spec as fs
from kilndesigner.v2.heat import gas, rays
from kilndesigner.v2.heat.from_spec import (
    HeatNotModelledError,
    Load,
    NotModelledError,
    Wood,
    ambient_from_spec,
    cavity_from_spec,
    draft_inputs_from_spec,
    elements_from_spec,
    elevation_from_spec,
    firing_time_from_spec,
    fuel_from_spec,
    geometry_summary_from_spec,
    ground_from_spec,
    heat_model_from_spec,
    layer_from_spec,
    rated_fuel_from_spec,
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
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OilDripSpec,
    OpeningSpec,
    RoofSpec,
    ShellSpec,
    SiteSpec,
    SpringingSpec,
    TargetSpec,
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
        "kilndesigner.v2.heat.draft",
        "kilndesigner.v2.heat.paths",
    }
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mod = node.module
            imported.add(mod)
            for alias in node.names:
                imported.add(f"{mod}.{alias.name}")
    assert not (imported & forbidden), f"forbidden imports found: {imported & forbidden}"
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
        "ground",
        "elements",
        "heat_model",
    ):
        assert counts[key]["pass"] + counts[key]["not_modelled"] == 52
    assert counts["geometry"]["pass"] > 20
    assert counts["target"]["pass"] >= 10
    assert counts["draft_inputs"]["pass"] > 30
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
    with pytest.raises(HeatNotModelledError, match="crossing"):
        geometry_summary_from_spec(church)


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
