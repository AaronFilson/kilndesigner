"""Direct adapter from ADR 0018 ``KilnSpec`` to ``v2/statics`` rigid-block limit analysis.

Replaces the v1 ``kilndesigner.model.Kiln`` boundary for ``v2/statics`` without importing
``kilndesigner.model``. Geometry bands, lining layers, restraints, and material properties are
resolved from ``KilnSpec`` and ``sources.py``; missing or unbounded geometry or unmapped library
materials produce an honest ``KilnStatics(..., missing=...)`` refusal rather than fabricated
numbers (ADR 0009, ADR 0017, ADR 0018).
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from functools import cache

from kilndesigner.library import materials
from kilndesigner.units import Q_, si
from kilndesigner.v2.spec import (
    Band,
    ChamberSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    RoofSpec,
    WallSpec,
)
from kilndesigner.v2.statics import arch, dome, rigid, sources
from kilndesigner.v2.statics.blocks import G
from kilndesigner.v2.statics.kiln import ON_STAND_IN, STATES, KilnStatics
from kilndesigner.working import Step

_BUTTRESS_RESTRAINTS = frozenset(
    {"buttresses", "battered-walls", "earth", "hillside", "bracing", "mortared-masonry"}
)
_CIRCULAR_PROFILES = frozenset({"circular-segment", "semicircle", "stilted"})


@cache
def _known_materials() -> frozenset[str]:
    return frozenset(materials())


@dataclass(frozen=True)
class _LayerData:
    material_id: str
    thickness: float
    density: float


@dataclass(frozen=True)
class _RoofLining:
    ring_material: str
    ring_thickness: float
    ring_density: float
    overburden: tuple[arch.Overburden, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class _WallLining:
    thickness: float
    density: float
    materials: tuple[str, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class _RowChamber:
    chamber: ChamberSpec
    roof: RoofSpec
    span: float
    rise: float
    z_floor: float
    z_spring: float
    lining: _RoofLining
    held: str


def statics_from_spec(spec: KilnSpec) -> KilnStatics:
    """Run ``v2/statics`` directly on a read-only ``KilnSpec`` (cold and hot)."""
    roofs, err = _primary_roofs(spec)
    if err is not None:
        return _refused("no roof", err)

    missing_form = next((rf for rf in roofs if rf.form is None), None)
    if missing_form is not None:
        return _refused(
            "unknown roof",
            f"roof {missing_form.name!r} has no resolved form (not given or open conflict)",
        )

    if any(rf.crosses is not None for rf in roofs):
        return _refused(
            "crossing vault",
            "a crossing vault (groin solid cut two ways) is not modelled from KilnSpec without "
            "CAD solids",
        )

    if all(rf.form == "flat" for rf in roofs):
        return _refused(
            "flat roof",
            "a flat roof here is fibre hung in a steel frame or a slab: not masonry the limit "
            "analysis takes; fibre anchoring is left out of v2 (ADR 0017)",
        )

    if all(rf.form == "open" for rf in roofs):
        return _open_top(spec, roofs[0])

    if any(rf.form == "dome" for rf in roofs):
        return _dome(spec, [rf for rf in roofs if rf.form == "dome"])

    vaults = [rf for rf in roofs if rf.form == "vault"]
    if not vaults:
        forms = ", ".join(sorted({str(rf.form) for rf in roofs}))
        return _refused("unknown roof", f"unsupported roof form(s): {forms}")

    if any(rf.profile == "catenary" for rf in vaults):
        if len(vaults) > 1:
            return _refused(
                "catenary arch", "multiple catenary vaults in one spec are not modelled together"
            )
        return _catenary(spec, vaults[0])

    unspanned = next((rf for rf in vaults if rf.spans is None), None)
    if unspanned is not None:
        return _refused(
            "sprung arch",
            f"vault {unspanned.name!r} span direction ('across' or 'along') is not given",
        )

    across = [rf for rf in vaults if rf.spans == "across"]
    along = [rf for rf in vaults if rf.spans == "along"]
    if across and not along:
        return _across_vaults(spec, across)
    if along and not across:
        return _row_vaults(spec, along)
    return _mixed_vaults(spec, across, along)


def _refused(kind: str, why: str) -> KilnStatics:
    return KilnStatics(
        kind,
        dict.fromkeys(STATES),
        missing=why,
        steps=(Step(name="Not modelled", value=why),),
    )


def _primary_roofs(spec: KilnSpec) -> tuple[list[RoofSpec], str | None]:
    if not spec.roofs:
        return [], "the spec has no roofs"
    non_sub = [rf for rf in spec.roofs if rf.form != "floor-above"]
    if not non_sub:
        return [], "only floor-above sub-chamber roofs are present"
    within_chambers = {ch.name for ch in spec.chambers if ch.within}
    outer = [rf for rf in non_sub if not rf.over or any(p not in within_chambers for p in rf.over)]
    return (outer or non_sub), None


def _finite_band(
    band: Band | None, label: str, *, positive: bool = True
) -> tuple[float | None, str | None]:
    if band is None:
        return None, f"{label} is not given"
    if not (math.isfinite(band.lo) and math.isfinite(band.hi) and math.isfinite(band.point)):
        return None, f"{label} has an unbounded/open band"
    if positive and (band.lo <= 0.0 or band.point <= 0.0):
        return None, f"{label} must be positive (got lo={band.lo:g})"
    if not positive and band.point < 0.0:
        return None, f"{label} must be non-negative (got {band.point:g})"
    return band.point, None


def _material_id(layer: LayerSpec) -> str | None:
    known = _known_materials()
    if layer.library is not None and layer.library in known:
        return layer.library
    if layer.library is None and layer.material in known:
        return layer.material
    return None


def _resolve_chamber(spec: KilnSpec, rf: RoofSpec) -> tuple[ChamberSpec | None, str | None]:
    if not rf.over:
        if len(spec.chambers) == 1:
            return spec.chambers[0], None
        return None, f"roof {rf.name!r} does not name the chamber it covers"
    by_name = {ch.name: ch for ch in spec.chambers}
    for name in rf.over:
        if name in by_name:
            return by_name[name], None
    return None, f"roof {rf.name!r} references unknown chamber(s): {', '.join(rf.over)}"


def _extract_roof_lining(rf: RoofSpec) -> tuple[_RoofLining | None, str | None]:
    layers = [la for lin in rf.linings for la in lin.layers]
    if not layers:
        return None, f"roof {rf.name!r} has no lining layers"

    if any(la.role == "ring" for la in layers):
        acting = [la for la in layers if la.role == "ring"]
        over = [la for la in layers if la.role != "ring"]
    else:
        acting = [layers[0]]
        for la in layers[1:]:
            if la.bonded is True:
                acting.append(la)
            else:
                break
        over = layers[len(acting) :]

    acting_data: list[_LayerData] = []
    for idx, la in enumerate(acting):
        mat_id = _material_id(la)
        if mat_id is None:
            desc = la.material or "not given"
            return (
                None,
                f"roof {rf.name!r} acting layer {idx + 1} material ({desc}) is not mapped to a "
                "library material",
            )
        thick, err = _finite_band(la.thickness, f"roof {rf.name!r} ring thickness")
        if err is not None:
            return None, err
        assert thick is not None
        acting_data.append(_LayerData(mat_id, thick, sources.density(mat_id)))

    if len({d.material_id for d in acting_data}) > 1:
        return None, f"roof {rf.name!r} acting ring has bonded layers of different materials"

    overburden: list[arch.Overburden] = []
    notes: list[str] = []
    for la in over:
        if la.thickness is None:
            notes.append(f"outer layer ({la.material or 'unnamed'}) thickness unprinted, left out")
            continue
        thick, err = _finite_band(la.thickness, f"roof {rf.name!r} outer layer thickness")
        if err is not None:
            return None, err
        assert thick is not None
        mat_id = _material_id(la)
        if mat_id is None:
            return (
                None,
                f"roof {rf.name!r} outer layer material ({la.material or 'not given'}) has "
                "thickness but is not mapped to a library material",
            )
        overburden.append(arch.Overburden(thick, sources.density(mat_id)))

    ring_mat = acting_data[0].material_id
    return (
        _RoofLining(
            ring_mat,
            sum(d.thickness for d in acting_data),
            acting_data[0].density,
            tuple(overburden),
            tuple(notes),
        ),
        None,
    )


def _extract_lining_layers(
    lining: LiningSpec, label: str
) -> tuple[list[_LayerData], list[str], str | None]:
    if not lining.layers:
        return [], [], f"{label} has no layers"
    resolved: list[_LayerData] = []
    notes: list[str] = []
    for idx, la in enumerate(lining.layers):
        mat_id = _material_id(la)
        if mat_id is None and idx == 0:
            desc = la.material or "not given"
            return (
                [],
                [],
                f"{label} primary layer material ({desc}) is not mapped to a library material",
            )
        if mat_id is None:
            notes.append(f"{label} outer layer ({la.material or 'unnamed'}) unmapped, left out")
            continue
        if la.thickness is None:
            if idx == 0:
                return [], [], f"{label} thickness is not given"
            notes.append(f"{label} outer layer ({mat_id}) thickness unprinted, left out")
            continue
        thick, err = _finite_band(la.thickness, f"{label} thickness")
        if err is not None:
            return [], [], err
        assert thick is not None
        resolved.append(_LayerData(mat_id, thick, sources.density(mat_id)))
    return resolved, notes, None


def _extract_wall_lining(
    ch: ChamberSpec, faces: tuple[str, ...]
) -> tuple[_WallLining | None, str | None]:
    matching = [
        w for w in ch.walls if not w.faces or "all" in w.faces or any(f in w.faces for f in faces)
    ]
    if not matching:
        return None, f"chamber {ch.name!r} has no wall lining for {', '.join(faces)}"

    last_err: str | None = None
    for w in matching:
        resolved, notes, err = _extract_lining_layers(w, f"chamber {ch.name!r} wall {w.name!r}")
        if err is not None:
            last_err = err
            continue
        total_t = sum(d.thickness for d in resolved)
        mean_rho = sum(d.density * d.thickness for d in resolved) / total_t
        return (
            _WallLining(total_t, mean_rho, tuple(d.material_id for d in resolved), tuple(notes)),
            None,
        )

    return None, last_err


def _restraint_kind(spec: KilnSpec, rf: RoofSpec, ch: ChamberSpec, height: float) -> str:
    if height <= 1e-6:
        return "none"
    relevant = [
        re
        for re in spec.restraints
        if not re.holds
        or any(h == rf.name or h == ch.name or h.startswith(f"{ch.name}.") for h in re.holds)
    ]
    if any(re.by in _BUTTRESS_RESTRAINTS for re in relevant):
        return "buttress"
    if any(w.backing_by in ("earth", "ground", "hillside") for w in ch.walls):
        return "buttress"
    return "frame"


def _springing_height(
    spec: KilnSpec, rf: RoofSpec, ch: ChamberSpec
) -> tuple[float | None, float | None, str | None]:
    z_floor, err = _finite_band(ch.z_floor, f"chamber {ch.name!r} floor level", positive=False)
    if err is not None:
        return None, None, err
    assert z_floor is not None

    if rf.springings:
        zs: list[float] = []
        for sp in rf.springings:
            z_val, sp_err = _finite_band(
                sp.z, f"roof {rf.name!r} springing {sp.name!r} level", positive=False
            )
            if sp_err is not None:
                return None, None, sp_err
            assert z_val is not None
            zs.append(z_val)
        if max(zs) - min(zs) > 1e-3:
            return (
                None,
                None,
                f"roof {rf.name!r} has uneven springings ({min(zs):.3f} to {max(zs):.3f} m)",
            )
        height = zs[0] - z_floor
        if height < -1e-6:
            return None, None, f"roof {rf.name!r} springing is below chamber {ch.name!r} floor"
        return z_floor, max(0.0, height), None

    h_band = spec.chamber_height(ch.name)
    height, h_err = _finite_band(h_band, f"chamber {ch.name!r} wall height", positive=False)
    return z_floor, height, h_err


def _arch_rise(
    rf: RoofSpec,
    z_floor: float,
    height: float,
    *,
    rise_band: Band | None = None,
    z_crown_band: Band | None = None,
    label_prefix: str = "",
) -> tuple[float | None, str | None]:
    prefix = label_prefix or f"roof {rf.name!r}"
    rb = rise_band if rise_band is not None else rf.rise
    if rb is not None:
        return _finite_band(rb, f"{prefix} rise")
    zc_b = z_crown_band if z_crown_band is not None else rf.z_crown
    if zc_b is not None:
        zc, err = _finite_band(zc_b, f"{prefix} crown level", positive=False)
        if err is not None:
            return None, err
        assert zc is not None
        rise = zc - (z_floor + height)
        if rise <= 0.0:
            return None, f"{prefix} crown ({zc:.3f} m) is not above springline"
        return rise, None
    return None, f"{prefix} rise is not given"


def _wall_crushing(wall_mats: tuple[str, ...]) -> float | None:
    vals = [c.value for m in wall_mats if (c := sources.crushing(m)) is not None]
    return min(vals) if vals else None


def _check_frame_growth(
    held: str, ring_mat: str
) -> tuple[tuple[float, float, sources.Sourced] | None, str | None]:
    if held != "frame":
        return None, None
    g = sources.growth(ring_mat)
    if g is None:
        return (
            None,
            f"thermal growth is not sourced for {ring_mat!r} (required for steel frame hot check)",
        )
    return g, None


# -------------------------------------------------------------------------------------- open top


def _open_top(spec: KilnSpec, rf: RoofSpec) -> KilnStatics:
    ch, err = _resolve_chamber(spec, rf)
    if err is not None:
        return _refused("no roof", err)
    assert ch is not None

    h, h_err = _finite_band(spec.chamber_height(ch.name), f"chamber {ch.name!r} height")
    if h_err is not None:
        return _refused("no roof", h_err)
    assert h is not None

    faces = ("wall",) if ch.plan == "circle" else ("left", "right", "front", "back")
    wl, w_err = _extract_wall_lining(ch, faces)
    if w_err is not None:
        return _refused("no roof", w_err)
    assert wl is not None

    base_stress = wl.density * G * h
    base_load = base_stress * wl.thickness
    hot_crush = _wall_crushing(wl.materials)
    hot_stands: bool | None = True
    missing: str | None = None
    if hot_crush is not None and base_stress > hot_crush:
        hot_stands = None
        missing = ON_STAND_IN

    stands: dict[str, bool | None] = {"cold": True, "hot": hot_stands}
    steps = (
        Step(
            name="No roof: the walls under their own weight",
            value=f"the base bed joint carries {base_load:.4g} N a metre of wall at its middle; "
            "nothing pushes the walls, so every bed joint's resultant is at its middle",
            formula="N = Σ ρ g t h; e = 0",
            inputs={
                "height": f"{h:.4g} m",
                "wall thickness": f"{wl.thickness:.4g} m",
                "mean density": f"{wl.density:.0f} kg/m³",
            },
            note="; ".join(wl.notes) if wl.notes else None,
        ),
    )
    return KilnStatics("no roof", stands, {"base load": base_load}, missing, steps)


# -------------------------------------------------------------------------------------- catenary


def _catenary(spec: KilnSpec, rf: RoofSpec) -> KilnStatics:
    ch, err = _resolve_chamber(spec, rf)
    if err is not None:
        return _refused("catenary arch", err)
    assert ch is not None

    lining, l_err = _extract_roof_lining(rf)
    if l_err is not None:
        return _refused("catenary arch", l_err)
    assert lining is not None

    if rf.spans not in ("across", "along"):
        return _refused("catenary arch", f"catenary roof {rf.name!r} span direction is not given")

    span_band = ch.length if rf.spans == "along" else ch.width
    span, s_err = _finite_band(span_band, f"chamber {ch.name!r} span")
    if s_err is not None:
        return _refused("catenary arch", s_err)
    assert span is not None

    z_floor, height, sp_err = _springing_height(spec, rf, ch)
    if sp_err is not None:
        return _refused("catenary arch", sp_err)
    assert z_floor is not None
    assert height is not None
    if height > 1e-3:
        return _refused(
            "catenary arch",
            f"catenary arch springing {height:.3f} m above floor is not modelled on fixed feet",
        )

    crown_h, c_err = _arch_rise(rf, z_floor, 0.0)
    if c_err is not None:
        return _refused("catenary arch", c_err)
    assert crown_h is not None

    sec = arch.catenary_ring(span, crown_h, lining.ring_thickness, lining.ring_density, 1.0, 40)
    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    on_stand_in = False
    for state in STATES:
        mu = (sources.MU_COLD if state == "cold" else sources.MU_HOT).value
        crush = sources.crushing(lining.ring_material) if state == "hot" else None
        n = len(sec.joints)
        p = rigid.Problem(sec, (mu,) * n, (crush.value,) * n if crush is not None else ())
        sol = rigid.solve(
            p, rigid.force_on(rigid.assemble(p), sec, arch.SUPPORT, 0, outward=True), 1
        )
        ok = sol.status is rigid.Status.OPTIMAL
        if (
            state == "hot"
            and not ok
            and crush is not None
            and rigid.solve(rigid.Problem(sec, (mu,) * n)).status is rigid.Status.OPTIMAL
        ):
            on_stand_in = True
            stands[state] = None
        else:
            stands[state] = ok
        numbers[f"least push at the feet, {state}"] = sol.value / 2 if ok else math.nan

    steps = (
        Step(
            name="The catenary ring",
            value=f"{span:.3f} m wide at the floor, {crown_h:.3f} m to the crown, "
            f"{lining.ring_material} {lining.ring_thickness:.4f} m thick, "
            "40 voussoirs on fixed feet",
            formula="z = h + a − a·cosh(x/a); joints normal to the curve",
            reference="combustion-and-masonry.md §6.6; the LP of rigid.py",
            note="; ".join(lining.notes) if lining.notes else None,
        ),
        Step(
            name="An admissible state, cold and hot",
            value=", ".join(f"{s}: {'found' if v else 'none'}" for s, v in stands.items()),
            inputs={
                k: f"{v:.4g} N/m ({si(Q_(v, 'N/m'), 'lbf/ft'):.4g} lbf/ft)"
                for k, v in numbers.items()
                if not math.isnan(v)
            },
        ),
    )
    return KilnStatics(
        "catenary arch", stands, numbers, ON_STAND_IN if on_stand_in else None, steps
    )


# ------------------------------------------------------------------------------------ round dome


def _sail_refusal(plan: str) -> KilnStatics:
    article = "an" if plan[0].lower() in "aeiou" else "a"
    return _refused(
        "sail dome",
        f"a dome over {article} {plan} plan (a sail dome) isn't a dome of revolution; 3-D "
        "sail-dome slicing is not modelled in the spec adapter",
    )


def _dome(spec: KilnSpec, domes: list[RoofSpec]) -> KilnStatics:
    if len(domes) > 1:
        for rf in domes:
            ch, _ = _resolve_chamber(spec, rf)
            if ch is not None and ch.plan not in ("circle", None):
                return _sail_refusal(ch.plan)
        return _refused("dome", "multiple round domes in one spec are not modelled together")

    rf = domes[0]
    ch, err = _resolve_chamber(spec, rf)
    if err is not None:
        return _refused("dome", err)
    assert ch is not None

    if ch.plan != "circle":
        if ch.plan is None:
            return _refused("dome", f"chamber {ch.name!r} plan is not given")
        return _sail_refusal(ch.plan)

    span, s_err = _finite_band(ch.diameter, f"chamber {ch.name!r} diameter")
    if s_err is not None:
        return _refused("dome", s_err)
    assert span is not None

    z_floor, height, sp_err = _springing_height(spec, rf, ch)
    if sp_err is not None:
        return _refused("dome", sp_err)
    assert z_floor is not None
    assert height is not None

    rise, r_err = _arch_rise(rf, z_floor, height)
    if r_err is not None:
        return _refused("dome", r_err)
    assert rise is not None
    if rise > span / 2 + 1e-9:
        return _refused(
            "dome", f"dome rise {rise:.3f} m exceeds half the diameter {span / 2:.3f} m"
        )
    rise = min(rise, span / 2)

    lining, l_err = _extract_roof_lining(rf)
    if l_err is not None:
        return _refused("dome", l_err)
    assert lining is not None

    wall_arg: tuple[float, float, float, int] | None = None
    wall_mat_for_crush = lining.ring_material
    wall_notes: tuple[str, ...] = ()
    if height > 1e-6:
        wl, w_err = _extract_wall_lining(ch, ("wall",))
        if w_err is not None:
            return _refused("dome", w_err)
        assert wl is not None
        if len(set(wl.materials)) > 1:
            return _refused("dome", "a round wall of several materials isn't built")
        courses = max(1, round(height / sources.COURSE.value))
        wall_arg = (wl.thickness, height, wl.density, courses)
        wall_mat_for_crush = wl.materials[0]
        wall_notes = wl.notes

    over = [(ob.thickness, ob.density) for ob in lining.overburden]
    shell = dome.DomeShell.from_span_rise(
        span, rise, lining.ring_thickness, lining.ring_density, rings=40
    )
    r_s = shell.radius * math.sin(shell.springing)

    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    steps: list[Step] = []
    any_stand_in = False
    for state in STATES:
        mu = sources.MU_COLD if state == "cold" else sources.MU_HOT
        crush = dome.stand_ins(lining.ring_material, wall_mat_for_crush) if state == "hot" else None
        sec = dome.section(shell, True, wall_arg, overburden=over)
        ok = rigid.solve(dome.problem(sec, mu.value, crush)).status is rigid.Status.OPTIMAL
        on_stand_in = (
            not ok
            and crush is not None
            and rigid.solve(dome.problem(sec, mu.value)).status is rigid.Status.OPTIMAL
        )
        if on_stand_in:
            any_stand_in = True
        stands[state] = None if on_stand_in else ok

        ground = dome.section(shell, True, overburden=over)
        p_g = dome.problem(ground, mu.value, crush)
        least = rigid.solve(p_g, rigid.force_on(rigid.assemble(p_g), ground, dome.GROUND, 0), 1)
        thrust = least.value / r_s if least.status is rigid.Status.OPTIMAL else math.nan
        numbers[f"springing push, {state}"] = thrust

        steps.append(
            Step(
                name=f"Dome of revolution ({state})",
                value=("found" if ok else "none")
                + (f"; thrust {thrust:.4g} N/m" if not math.isnan(thrust) else ""),
                formula="R = (D²/4 + h²)/(2h); conical joints with hoop compression",
                reference=mu.reference,
                note="; ".join((*lining.notes, *wall_notes)) or mu.note,
            )
        )

    return KilnStatics(
        "dome of revolution",
        stands,
        numbers,
        ON_STAND_IN if any_stand_in else None,
        tuple(steps),
    )


# --------------------------------------------------------------------------- across-width arches


def _resolve_across_stations(
    rf: RoofSpec, ch: ChamberSpec, z_floor: float, base_height: float
) -> tuple[list[tuple[str, float, float, float, str | None]], str | None]:
    if rf.stations:
        out: list[tuple[str, float, float, float, str | None]] = []
        for st in rf.stations:
            prof = st.profile or rf.profile
            span, s_err = _finite_band(st.span or ch.width, f"station {st.name!r} span")
            if s_err is not None:
                return [], s_err
            assert span is not None
            st_h = base_height
            if st.springings:
                sp_zs: list[float] = []
                for sp in st.springings:
                    z_v, sp_err = _finite_band(
                        sp.z, f"station {st.name!r} springing {sp.name!r}", positive=False
                    )
                    if sp_err is not None:
                        return [], sp_err
                    assert z_v is not None
                    sp_zs.append(z_v)
                st_h = max(0.0, sum(sp_zs) / len(sp_zs) - z_floor)
            rise, r_err = _arch_rise(
                rf,
                z_floor,
                st_h,
                rise_band=st.rise,
                z_crown_band=st.z_crown,
                label_prefix=f"station {st.name!r}",
            )
            if r_err is not None:
                return [], r_err
            assert rise is not None
            out.append((st.name, span, rise, st_h, prof))
        return out, None

    base_span, s_err = _finite_band(ch.width, f"chamber {ch.name!r} width")
    if s_err is not None:
        return [], s_err
    assert base_span is not None
    base_rise, r_err = _arch_rise(rf, z_floor, base_height)
    if r_err is not None:
        return [], r_err
    assert base_rise is not None

    if len(ch.stations) > 1:
        out = []
        for cst in ch.stations:
            w_val, w_err = _finite_band(cst.width, f"plan station {cst.name!r} width")
            if w_err is not None:
                return [], w_err
            assert w_val is not None
            out.append((cst.name, w_val, base_rise * (w_val / base_span), base_height, rf.profile))
        return out, None

    return [("", base_span, base_rise, base_height, rf.profile)], None


def _build_across_section(
    span: float,
    rise: float,
    height: float,
    profile: str | None,
    lining: _RoofLining,
    wall: _WallLining | None,
    held: str,
) -> tuple[rigid.Section | None, str | None]:
    if profile is not None and profile not in _CIRCULAR_PROFILES:
        return None, f"arch profile {profile!r} is not modelled as a circular ring"

    eff_rise = rise
    eff_height = height
    if rise > span / 2 + 1e-9:
        if profile != "stilted":
            return None, f"arch rise {rise:.3f} m exceeds half the span {span / 2:.3f} m"
        eff_height += rise - span / 2
        eff_rise = span / 2

    ring = arch.ArchRing.from_span_rise(
        span,
        min(eff_rise, span / 2),
        lining.ring_thickness,
        lining.ring_density,
        depth=1.0,
        voussoirs=40,
        overburden=lining.overburden,
    )
    if eff_height <= 1e-6:
        return ring.section(centre_z=-ring.radius * math.cos(ring.half_angle)), None

    assert wall is not None
    courses = max(1, round(eff_height / sources.COURSE.value))
    return arch.on_walls(ring, wall.thickness, eff_height, wall.density, courses, held), None


def _solve_arch_section(
    sec: rigid.Section,
    held: str,
    ring_mat: str,
    wall_mats: tuple[str, ...],
    state: str,
) -> tuple[bool, float, float, bool]:
    mu = (sources.MU_COLD if state == "cold" else sources.MU_HOT).value
    wall_crush = _wall_crushing(wall_mats)
    ring_crush_s = sources.crushing(ring_mat)
    ring_crush = ring_crush_s.value if ring_crush_s is not None else None

    mus: list[float] = []
    crushes: list[float | None] = []
    for j in sec.joints:
        tags = (sec.bodies[j.a].tag, sec.bodies[j.b].tag)
        at_sup = any(t.startswith(("frame", "buttress")) for t in tags)
        mus.append(0.0 if at_sup else mu)
        limits: list[float] = []
        if state == "hot" and not at_sup:
            for t in tags:
                if t == arch.VOUSSOIR and ring_crush is not None:
                    limits.append(ring_crush)
                elif t.startswith(("wall", "skewback")) and wall_crush is not None:
                    limits.append(wall_crush)
        crushes.append(min(limits) if limits else None)

    has_crush = state == "hot" and any(c is not None for c in crushes)
    p = rigid.Problem(sec, tuple(mus), tuple(crushes) if has_crush else ())

    if held == arch.SUPPORT:
        sol = rigid.solve(p)
        ok = sol.status is rigid.Status.OPTIMAL
        on_stand_in = (
            state == "hot"
            and not ok
            and has_crush
            and rigid.solve(rigid.Problem(sec, tuple(mus))).status is rigid.Status.OPTIMAL
        )
        return ok, (0.0 if ok else math.nan), (0.0 if ok else math.nan), on_stand_in

    cost = rigid.force_on(rigid.assemble(p), sec, held, 0, outward=True)
    lo = rigid.solve(p, cost, 1)
    ok = lo.status is rigid.Status.OPTIMAL
    on_stand_in = (
        state == "hot"
        and not ok
        and has_crush
        and rigid.solve(rigid.Problem(sec, tuple(mus))).status is rigid.Status.OPTIMAL
    )
    least = lo.value / 2 / sec.depth if ok else math.nan
    hi = rigid.solve(p, cost, -1)
    most = hi.value / 2 / sec.depth if hi.status is rigid.Status.OPTIMAL else hi.value
    return ok, least, most, on_stand_in


def _across_vaults(spec: KilnSpec, roofs: list[RoofSpec]) -> KilnStatics:
    stands: dict[str, bool | None] = dict.fromkeys(STATES, True)
    numbers: dict[str, float] = {}
    steps: list[Step] = []
    any_stand_in = False

    for rf in roofs:
        ch, err = _resolve_chamber(spec, rf)
        if err is not None:
            return _refused("sprung arch", err)
        assert ch is not None
        if ch.plan not in ("rectangle", None):
            return _refused(
                "sprung arch",
                f"a sprung arch over a {ch.plan} plan isn't cut into a plane section",
            )

        lining, l_err = _extract_roof_lining(rf)
        if l_err is not None:
            return _refused("sprung arch", l_err)
        assert lining is not None

        z_floor, height, sp_err = _springing_height(spec, rf, ch)
        if sp_err is not None:
            return _refused("sprung arch", sp_err)
        assert z_floor is not None
        assert height is not None

        stations, st_err = _resolve_across_stations(rf, ch, z_floor, height)
        if st_err is not None:
            return _refused("sprung arch", st_err)

        need_walls = any(
            st_h > 1e-6 or st_rise > st_span / 2 + 1e-9 for _, st_span, st_rise, st_h, _ in stations
        )
        wall: _WallLining | None = None
        if need_walls:
            wall, w_err = _extract_wall_lining(ch, ("left", "right"))
            if w_err is not None:
                return _refused("sprung arch", w_err)

        held = _restraint_kind(spec, rf, ch, height)
        if height <= 1e-6 and not need_walls:
            held = "none"
            support_tag = arch.SUPPORT
        else:
            support_tag = held

        g_info, g_err = _check_frame_growth(held, lining.ring_material)
        if g_err is not None:
            return _refused("sprung arch", g_err)

        roof_prefix = f"{rf.name}: " if len(roofs) > 1 else ""
        wall_mats = wall.materials if wall is not None else ()
        for st_name, span, rise, st_h, prof in stations:
            sec, sec_err = _build_across_section(span, rise, st_h, prof, lining, wall, held)
            if sec_err is not None:
                return _refused("sprung arch", sec_err)
            assert sec is not None

            where = f" at {st_name}" if st_name else ""
            for state in STATES:
                ok, least, most, on_si = _solve_arch_section(
                    sec, support_tag, lining.ring_material, wall_mats, state
                )
                if on_si:
                    any_stand_in = True
                    stands[state] = None
                elif stands[state] is not None:
                    stands[state] = bool(stands[state]) and ok

                if support_tag != arch.SUPPORT:
                    numbers[f"{roof_prefix}least on the {held}{where}, {state}"] = least
                    if state == "hot":
                        numbers[f"{roof_prefix}most on the {held}{where}, hot"] = most
                else:
                    numbers[f"{roof_prefix}least push at the feet{where}, {state}"] = least

            if g_info is not None:
                numbers[f"{roof_prefix}ring thermal growth{where}, hot"] = span * g_info[1]

            steps.append(
                Step(
                    name=f"Across-draft arch ({rf.name}{where})",
                    value=f"span {span:.3f} m, rise {rise:.3f} m, springline {st_h:.3f} m, "
                    f"ring {lining.ring_material} {lining.ring_thickness:.4f} m, held by {held}",
                    formula="rigid-block limit analysis on circular arch ring and coursed walls",
                    reference=g_info[2].reference if g_info is not None else None,
                    note="; ".join((*lining.notes, *(wall.notes if wall is not None else ())))
                    or None,
                )
            )

    return KilnStatics(
        "cross-section",
        stands,
        numbers,
        ON_STAND_IN if any_stand_in else None,
        tuple(steps),
    )


# ------------------------------------------------------------------------ along-draft / row arches


def _find_between_wall(spec: KilnSpec, ch_a: ChamberSpec, ch_b: ChamberSpec) -> WallSpec | None:
    pair = {ch_a.name, ch_b.name}
    for w in spec.walls:
        if pair <= set(w.between):
            return w
    return None


def _subdivide_wall_courses(
    s_lo: float,
    s_hi: float,
    foot: float,
    top: float,
    keys: list[float],
    wall_rho: float,
    tag: str,
    bodies: list[rigid.Body],
    joints: list[rigid.Joint],
    ground_idx: int,
) -> list[tuple[float, float, int]]:
    """Build level masonry courses between ``foot`` and ``top``, split at ``keys``."""
    marks = [foot, *sorted({k for k in keys if foot + 1e-4 < k < top - 1e-4}), top]
    levels: list[float] = [foot]
    for za, zb in itertools.pairwise(marks):
        n = max(1, round((zb - za) / sources.COURSE.value))
        levels.extend(za + (zb - za) * i / n for i in range(1, n + 1))

    width = s_hi - s_lo
    s_mid = (s_lo + s_hi) / 2.0
    course_records: list[tuple[float, float, int]] = []
    for k, (za, zb) in enumerate(itertools.pairwise(levels)):
        dz = zb - za
        idx = len(bodies)
        bodies.append(
            rigid.Body(
                f"{tag}, course {k + 1}",
                wall_rho * G * width * dz,
                (s_mid, (za + zb) / 2.0),
                False,
                tag,
            )
        )
        course_records.append((za, zb, idx))
        prev = ground_idx if k == 0 else course_records[k - 1][2]
        joints.append(rigid.Joint(prev, idx, ((s_lo, za), (s_hi, za)), ((0.0, 1.0),) * 2, 1.0))
    return course_records


def _course_at(records: list[tuple[float, float, int]], z: float) -> int:
    return min(records, key=lambda r: abs(0.5 * (r[0] + r[1]) - z))[2]


def _polygon_area_centroid(pts: list[tuple[float, float]]) -> tuple[float, float, float]:
    a = cx = cz = 0.0
    for (x0, z0), (x1, z1) in zip(pts, pts[1:] + pts[:1], strict=True):
        c = x0 * z1 - x1 * z0
        a += c
        cx += (x0 + x1) * c
        cz += (z0 + z1) * c
    a /= 2.0
    return abs(a), cx / (6.0 * a), cz / (6.0 * a)


def _add_end_skewback(
    side: str,
    s_in: float,
    s_out: float,
    s_e: float,
    z_spring: float,
    z_e: float,
    wall_density: float,
    wall_tag: str,
    top_course_idx: int,
    bodies: list[rigid.Body],
    joints: list[rigid.Joint],
) -> tuple[int, tuple[tuple[float, float], ...]]:
    poly = [(s_in, z_spring), (s_e, z_e), (s_out, z_e), (s_out, z_spring)]
    area, cx, cz = _polygon_area_centroid(poly)
    sk_idx = len(bodies)
    bodies.append(
        rigid.Body(f"skewback {side}", wall_density * G * area, (cx, cz), False, wall_tag)
    )
    lo_s, hi_s = min(s_in, s_out), max(s_in, s_out)
    joints.append(
        rigid.Joint(
            top_course_idx,
            sk_idx,
            ((lo_s, z_spring), (hi_s, z_spring)),
            ((0.0, 1.0),) * 2,
            1.0,
        )
    )
    return sk_idx, ((s_out, z_spring), (s_out, z_e))


def _row_vaults(spec: KilnSpec, roofs: list[RoofSpec]) -> KilnStatics:
    kind = "arches along the draft"
    items: list[_RowChamber] = []
    for rf in roofs:
        ch, err = _resolve_chamber(spec, rf)
        if err is not None:
            return _refused(kind, err)
        assert ch is not None
        if rf.profile is not None and rf.profile not in _CIRCULAR_PROFILES:
            return _refused(kind, f"arch profile {rf.profile!r} is not modelled along the draft")
        span, s_err = _finite_band(ch.length, f"chamber {ch.name!r} length")
        if s_err is not None:
            return _refused(kind, s_err)
        assert span is not None
        z_floor, height, sp_err = _springing_height(spec, rf, ch)
        if sp_err is not None:
            return _refused(kind, sp_err)
        assert z_floor is not None
        assert height is not None
        rise, r_err = _arch_rise(rf, z_floor, height)
        if r_err is not None:
            return _refused(kind, r_err)
        assert rise is not None
        if rise > span / 2 + 1e-9:
            return _refused(kind, f"arch rise {rise:.3f} m exceeds half the span {span / 2:.3f} m")
        lining, l_err = _extract_roof_lining(rf)
        if l_err is not None:
            return _refused(kind, l_err)
        assert lining is not None
        held = _restraint_kind(spec, rf, ch, height)
        items.append(
            _RowChamber(ch, rf, span, min(rise, span / 2), z_floor, z_floor + height, lining, held)
        )

    if len(items) == 1:
        return _single_along_chamber(items[0], kind)

    return _solve_multi_chamber_row(spec, items, kind)


def _single_along_chamber(it: _RowChamber, kind: str) -> KilnStatics:
    h = it.z_spring - it.z_floor
    wall: _WallLining | None = None
    if h > 1e-6:
        wall, w_err = _extract_wall_lining(it.chamber, ("front", "back"))
        if w_err is not None:
            return _refused(kind, w_err)
    held = "none" if h <= 1e-6 else it.held
    g_info, g_err = _check_frame_growth(held, it.lining.ring_material)
    if g_err is not None:
        return _refused(kind, g_err)
    sec, sec_err = _build_across_section(
        it.span, it.rise, h, it.roof.profile, it.lining, wall, held
    )
    assert sec_err is None
    assert sec is not None
    support_tag = arch.SUPPORT if held == "none" else held
    wall_mats = wall.materials if wall is not None else ()
    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    any_si = False
    for state in STATES:
        ok, least, most, on_si = _solve_arch_section(
            sec, support_tag, it.lining.ring_material, wall_mats, state
        )
        if on_si:
            any_si = True
            stands[state] = None
        else:
            stands[state] = ok
        if support_tag != arch.SUPPORT:
            numbers[f"least on the {held}, {state}"] = least
            if state == "hot":
                numbers[f"most on the {held}, hot"] = most
        else:
            numbers[f"least push at the feet, {state}"] = least
    if g_info is not None:
        numbers["ring thermal growth, hot"] = it.span * g_info[1]
    steps = (
        Step(
            name="Along-draft arch",
            value=f"span {it.span:.3f} m, rise {it.rise:.3f} m, held by {held}",
            formula="rigid-block limit analysis along the draft",
            note="; ".join(it.lining.notes) if it.lining.notes else None,
        ),
    )
    return KilnStatics(kind, stands, numbers, ON_STAND_IN if any_si else None, steps)


def _resolve_row_walls(
    spec: KilnSpec, items: list[_RowChamber]
) -> tuple[list[_WallLining] | None, str | None]:
    front_w, f_err = _extract_wall_lining(items[0].chamber, ("front",))
    if f_err is not None:
        return None, f_err
    assert front_w is not None
    walls = [front_w]
    for a, b in itertools.pairwise(items):
        shared = _find_between_wall(spec, a.chamber, b.chamber)
        if shared is None:
            return (
                None,
                f"no shared wall defined between {a.chamber.name!r} and {b.chamber.name!r}",
            )
        resolved, notes, w_err = _extract_lining_layers(
            shared.lining, f"shared wall {shared.name!r}"
        )
        if w_err is not None:
            return None, w_err
        total_t = sum(d.thickness for d in resolved)
        mean_rho = sum(d.density * d.thickness for d in resolved) / total_t
        walls.append(
            _WallLining(total_t, mean_rho, tuple(d.material_id for d in resolved), tuple(notes))
        )
    back_w, b_err = _extract_wall_lining(items[-1].chamber, ("back",))
    if b_err is not None:
        return None, b_err
    assert back_w is not None
    walls.append(back_w)
    return walls, None


def _solve_multi_chamber_row(spec: KilnSpec, items: list[_RowChamber], kind: str) -> KilnStatics:
    walls, w_err = _resolve_row_walls(spec, items)
    if w_err is not None:
        return _refused(kind, w_err)
    assert walls is not None

    held = "buttress" if any(it.held == "buttress" for it in items) else "frame"
    for it in items:
        _, g_err = _check_frame_growth(held, it.lining.ring_material)
        if g_err is not None:
            return _refused(kind, g_err)

    bodies: list[rigid.Body] = [rigid.Body("ground", 0.0, (0.0, -0.1), True, "ground")]
    joints: list[rigid.Joint] = []
    ground_idx = 0

    wall_s: list[tuple[float, float]] = []
    cur = 0.0
    for idx, wl in enumerate(walls):
        wall_s.append((cur, cur + wl.thickness))
        cur += wl.thickness
        if idx < len(items):
            cur += items[idx].span
    shift = cur / 2.0

    wall_courses: list[list[tuple[float, float, int]]] = []
    wall_materials: dict[str, tuple[str, ...]] = {}
    for k, wl in enumerate(walls):
        s_lo, s_hi = wall_s[k][0] - shift, wall_s[k][1] - shift
        adj = (
            [items[0]] if k == 0 else ([items[-1]] if k == len(items) else [items[k - 1], items[k]])
        )
        foot = min(it.z_floor for it in adj)
        springs = [it.z_spring for it in adj]
        top = max(max(springs), foot + sources.COURSE.value)
        tag = f"wall {k}"
        wall_materials[tag] = wl.materials
        wall_courses.append(
            _subdivide_wall_courses(
                s_lo, s_hi, foot, top, springs, wl.density, tag, bodies, joints, ground_idx
            )
        )

    voussoir_materials: dict[str, str] = {}
    end_holders: dict[str, list[tuple[int, tuple[tuple[float, float], ...]]]] = {
        "front": [],
        "back": [],
    }
    for i, it in enumerate(items):
        ring = arch.ArchRing.from_span_rise(
            it.span,
            it.rise,
            it.lining.ring_thickness,
            it.lining.ring_density,
            depth=1.0,
            voussoirs=30,
            overburden=it.lining.overburden,
        )
        zc = it.z_spring - ring.radius * math.cos(ring.half_angle)
        s_mid = (wall_s[i][1] - shift) + it.span / 2.0
        asec = ring.section(centre_z=zc)
        n_v = ring.voussoirs
        v_tag = f"voussoir {i}"
        voussoir_materials[v_tag] = it.lining.ring_material
        v_offset = len(bodies)
        for b in asec.bodies[:n_v]:
            loads = tuple((lx + s_mid, lz, fx, fz) for lx, lz, fx, fz in b.loads)
            bodies.append(
                rigid.Body(
                    f"ch{i + 1} {b.name}",
                    b.weight,
                    (b.centroid[0] + s_mid, b.centroid[1]),
                    False,
                    v_tag,
                    loads=loads,
                )
            )
        for j in asec.joints[1:-1]:
            pts = tuple((px + s_mid, pz) for px, pz in j.points)
            joints.append(rigid.Joint(j.a + v_offset, j.b + v_offset, pts, j.normals, 1.0))

        skewed = ring.half_angle < math.pi / 2 - 1e-9
        ro = ring.radius + ring.thickness

        j_front = asec.joints[-1]
        f_pts = tuple((px + s_mid, pz) for px, pz in j_front.points)
        front_holder = _course_at(wall_courses[i], it.z_spring)
        if i == 0 and skewed and abs(it.z_spring - wall_courses[0][-1][1]) < 1e-4:
            s_lo0, s_hi0 = wall_s[0][0] - shift, wall_s[0][1] - shift
            s_e = max(s_lo0, s_mid - ro * math.sin(ring.half_angle))
            z_e = zc + ro * math.cos(ring.half_angle)
            front_holder, face = _add_end_skewback(
                "front",
                s_hi0,
                s_lo0,
                s_e,
                it.z_spring,
                z_e,
                walls[0].density,
                "wall 0",
                wall_courses[0][-1][2],
                bodies,
                joints,
            )
            end_holders["front"].append((front_holder, face))
        joints.append(rigid.Joint(j_front.a + v_offset, front_holder, f_pts, j_front.normals, 1.0))

        j_back = asec.joints[0]
        b_pts = tuple((px + s_mid, pz) for px, pz in j_back.points)
        back_holder = _course_at(wall_courses[i + 1], it.z_spring)
        if i == len(items) - 1 and skewed and abs(it.z_spring - wall_courses[-1][-1][1]) < 1e-4:
            s_lom, s_him = wall_s[-1][0] - shift, wall_s[-1][1] - shift
            s_e = min(s_him, s_mid + ro * math.sin(ring.half_angle))
            z_e = zc + ro * math.cos(ring.half_angle)
            back_holder, face = _add_end_skewback(
                "back",
                s_lom,
                s_him,
                s_e,
                it.z_spring,
                z_e,
                walls[-1].density,
                f"wall {len(items)}",
                wall_courses[-1][-1][2],
                bodies,
                joints,
            )
            end_holders["back"].append((back_holder, face))
        joints.append(rigid.Joint(back_holder, j_back.b + v_offset, b_pts, j_back.normals, 1.0))

    s_front_out = wall_s[0][0] - shift
    s_back_out = wall_s[-1][1] - shift
    if held == "buttress":
        end_holders["front"] = [
            (idx, ((s_front_out, za), (s_front_out, zb))) for za, zb, idx in wall_courses[0]
        ] + end_holders["front"]
        end_holders["back"] = [
            (idx, ((s_back_out, za), (s_back_out, zb))) for za, zb, idx in wall_courses[-1]
        ] + end_holders["back"]
    else:
        for end, recs, s_out in (
            ("front", wall_courses[0], s_front_out),
            ("back", wall_courses[-1], s_back_out),
        ):
            if not end_holders[end]:
                za, zb, idx = recs[-1]
                end_holders[end].append((idx, ((s_out, za), (s_out, zb))))

    for end, x_pos, nx in (("front", s_front_out - 0.1, 1.0), ("back", s_back_out + 0.1, -1.0)):
        sup_idx = len(bodies)
        bodies.append(
            rigid.Body(f"{held} {end}", 0.0, (x_pos, items[0].z_spring), True, f"{held} {end}")
        )
        for target_idx, pts in end_holders[end]:
            joints.append(rigid.Joint(sup_idx, target_idx, pts, ((nx, 0.0),) * 2, 1.0))

    sec = rigid.Section(tuple(bodies), tuple(joints), 1.0)
    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    any_si = False
    for state in STATES:
        mu = (sources.MU_COLD if state == "cold" else sources.MU_HOT).value
        mus: list[float] = []
        crushes: list[float | None] = []
        for j in sec.joints:
            ta, tb = sec.bodies[j.a].tag, sec.bodies[j.b].tag
            at_sup = ta.startswith(("frame", "buttress")) or tb.startswith(("frame", "buttress"))
            mus.append(0.0 if at_sup else mu)
            limits: list[float] = []
            if state == "hot" and not at_sup:
                for t in (ta, tb):
                    if (
                        t in voussoir_materials
                        and (cs := sources.crushing(voussoir_materials[t])) is not None
                    ):
                        limits.append(cs.value)
                    elif (
                        t in wall_materials
                        and (wc := _wall_crushing(wall_materials[t])) is not None
                    ):
                        limits.append(wc)
            crushes.append(min(limits) if limits else None)

        has_crush = state == "hot" and any(c is not None for c in crushes)
        p = rigid.Problem(sec, tuple(mus), tuple(crushes) if has_crush else ())
        asm = rigid.assemble(p)
        ends = {
            end: rigid.force_on(asm, sec, f"{held} {end}", 0, outward=True)
            for end in ("front", "back")
        }
        cost = ends["front"] + ends["back"]
        lo = rigid.solve(p, cost, 1)
        ok = lo.status is rigid.Status.OPTIMAL
        on_si = (
            state == "hot"
            and not ok
            and has_crush
            and rigid.solve(rigid.Problem(sec, tuple(mus))).status is rigid.Status.OPTIMAL
        )
        if on_si:
            any_si = True
            stands[state] = None
        else:
            stands[state] = ok
        for end, cvec in ends.items():
            numbers[f"least on the {held} at the {end}, {state}"] = (
                float(cvec @ lo.x) if lo.x is not None else math.nan
            )
        if state == "hot":
            hi = rigid.solve(p, cost, -1)
            for end, cvec in ends.items():
                numbers[f"most on the {held} at the {end}, hot"] = (
                    float(cvec @ hi.x) if hi.x is not None else hi.value
                )

    steps = (
        Step(
            name="Section along the row",
            value=f"{len(items)} chambers along the draft, held at the ends by {held}",
            formula="coupled rigid-block LP across all chamber arches and shared walls",
        ),
    )
    return KilnStatics(kind, stands, numbers, ON_STAND_IN if any_si else None, steps)


def _mixed_vaults(spec: KilnSpec, across: list[RoofSpec], along: list[RoofSpec]) -> KilnStatics:
    r_across = _across_vaults(spec, across)
    if r_across.missing is not None and r_across.all_stand is None:
        return r_across
    r_along = _row_vaults(spec, along)
    if r_along.missing is not None and r_along.all_stand is None:
        return r_along

    stands: dict[str, bool | None] = {}
    for s in STATES:
        va, vb = r_across.stands[s], r_along.stands[s]
        stands[s] = None if va is None or vb is None else bool(va) and bool(vb)
    numbers = {**r_across.numbers, **r_along.numbers}
    missing = r_across.missing or r_along.missing
    return KilnStatics(
        "mixed across/along vaults",
        stands,
        numbers,
        missing,
        (*r_across.steps, *r_along.steps),
    )
