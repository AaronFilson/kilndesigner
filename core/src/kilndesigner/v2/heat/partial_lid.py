"""Open-top partial shard lid for v2's heat model (V2-2, `docs/planning/02-plan.md`).

Models an open-topped kiln covered partially by loose ceramic shards (such as Mansimran Singh's
low-fire updraft kiln, ``examples/archive/design2/singh-lowfire.yaml``: 3 in loose pottery/saggar
shards covering 80 % of the top, leaving 20 % open as an exhaust aperture).

Physical model & cited assumptions:
- **Area split**: effective open-top area ``A_open`` splits into a covered shard shield of area
  ``cover_share * A_open`` (a 1-D finite-volume ``CellWall`` / ``Face``) and an open exhaust
  aperture of area ``(1 - cover_share) * A_open`` (a black ``Opening`` at ``t_ambient``, ADR 0017
  H13). Unprinted geometry (``open_area``, ``cover_share``, ``thickness``) is never fabricated.
- **Shard thermophysical properties**: no thermal conductivity or packing void fraction is measured
  for loose piled pottery shards (`02-plan.md` line 452). Unless a custom ``Layer`` or stated
  ``void_fraction`` is supplied, the shards take the library's porous fired-clay ceramic surrogate
  ``fireclay-brick-porous-norton`` (Norton *Refractories* 1942 Table 76, 26.7 % porosity,
  1900 kg/m³; VDI Heat Atlas 2nd ed. fireclay ``c_p(T)`` from 400 °C; Lienhard Table A.2
  ``FIRED_CLAY_CP`` 800 J/(kg·K) at 24 °C, ``sources.py``). When ``void_fraction > 0`` is given,
  effective bulk density and conductivity scale as ``(1 - void_fraction)`` while specific heat per
  kg of clay stays unchanged. Gas/flame permeation through inter-shard gaps is not modelled.
- **Emissivity**: Osborn 1985 firebrick hot-face line (``sources.EMISSIVITY_LINES``; default
  ``"dense-medium"``, medium-Al₂O₃ firebrick) scaled by ``sources.HEMISPHERICAL`` (0.95, Jones
  et al. 2019 Fig. 6).
- **Outer boundary**: horizontal plate facing up (`Lloyd & Moran` natural convection via
  `kilndesigner.thermal.surface.convection_coefficient`) plus grey radiation to ``t_ambient``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from kilndesigner.library import material
from kilndesigner.thermal.air import air
from kilndesigner.thermal.conductivity import Conductivity
from kilndesigner.thermal.surface import GRAVITY, STEFAN_BOLTZMANN, radiation_coefficient
from kilndesigner.thermal.transient import HeatCapacity, Layer
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import sources as src
from kilndesigner.v2.heat.gas import Products, still_air
from kilndesigner.v2.heat.walls import CellWall, Outside
from kilndesigner.v2.heat.zone import Face, Line, Opening, line, natural_h
from kilndesigner.working import Step

DEFAULT_SHARD_MATERIAL = "fireclay-brick-porous-norton"
DEFAULT_EMISSIVITY_LINE = "dense-medium"

SHARD_NOTE = (
    "no thermal conductivity or packing void fraction is measured for loose piled pottery shards "
    "(02-plan.md); modelled as porous fireclay ceramic (Norton 1942 Table 76; VDI Heat Atlas "
    "fireclay c_p; Lienhard 24 °C) with optional stated void_fraction scaling (1 − φ); permeable "
    "smoke/flame bleed through gaps between shards is not modelled"
)


@dataclass(frozen=True)
class ShardOuterSurface:
    """Facing-up still air (Lloyd–Moran, continuous ``max(0.54·Ra^¼, 0.15·Ra^⅓)`` across
    transition for smooth DAE root-finding) and grey radiation on a shard cover's top face."""

    length: float
    emissivity: Line

    def coefficient(self, t_surface: float, t_ambient: float) -> float:
        film_t = min(max(0.5 * (t_surface + t_ambient), 250.0), 1000.0)
        film = air(film_t)
        ra = (
            GRAVITY
            / film.temperature
            * abs(t_surface - t_ambient)
            * self.length**3
            / (film.kinematic_viscosity * film.diffusivity)
        )
        nu = max(0.54 * ra**0.25, 0.15 * ra ** (1.0 / 3.0))
        h_conv = nu * film.conductivity / self.length
        eps = float(self.emissivity(np.array([t_surface]))[0])
        h_rad = radiation_coefficient(eps, t_surface, t_ambient)
        return h_conv + h_rad


@dataclass(frozen=True)
class LidExchange:
    """Instantaneous radiative and convective heat exchange on a partial shard lid (W)."""

    q_cover_rad: float
    q_cover_conv: float
    q_cover_in: float
    q_cover_out: float
    q_exhaust_rad: float
    q_total_loss: float
    h_cover_in: float
    h_cover_out: float


@dataclass(frozen=True)
class PartialLid:
    """A partially covered open-top roof: covered shard shield ``CellWall`` + open exhaust port."""

    open_area: float
    cover_share: float
    thickness: float
    covered_area: float
    exhaust_area: float
    wall: CellWall
    emissivity: Line
    face: Face
    exhaust: Opening
    t_ambient: float
    void_fraction: float
    material_id: str
    characteristic_length: float
    steps: tuple[Step, ...]

    @property
    def exhaust_share(self) -> float:
        return 1.0 - self.cover_share

    def exhaust_radiation(
        self,
        t_chamber: float,
        emissivity: float = 1.0,
        t_surroundings: float | None = None,
    ) -> float:
        """Net radiative heat loss through the open exhaust aperture (W, ADR 0017 H13)."""
        if self.exhaust_area <= 0.0:
            return 0.0
        t_surr = self.t_ambient if t_surroundings is None else t_surroundings
        return emissivity * self.exhaust_area * STEFAN_BOLTZMANN * (t_chamber**4 - t_surr**4)

    def cover_radiation(self, t_chamber: float, t_hot: float, view_factor: float = 1.0) -> float:
        """Net radiative heat into the covered shard shield's hot face (W)."""
        eps = float(self.emissivity(np.array([t_hot]))[0])
        return eps * self.covered_area * view_factor * STEFAN_BOLTZMANN * (t_chamber**4 - t_hot**4)

    def cover_convection_h(
        self,
        t_gas: float,
        t_hot: float,
        height: float,
        products: Products | None = None,
        forced_h: float = 0.0,
    ) -> float:
        """Inside convective coefficient (W/(m^2*K)) on the shard cover's underside."""
        p = still_air(self.t_ambient) if products is None else products
        h_nat = float(natural_h(p, np.array([t_gas]), np.array([t_hot]), np.array([height]))[0])
        return max(h_nat, forced_h)

    def cover_convection(
        self,
        t_gas: float,
        t_hot: float,
        height: float,
        products: Products | None = None,
        forced_h: float = 0.0,
    ) -> float:
        """Convective heat transfer from chamber gas into the shard cover's hot face (W)."""
        h = self.cover_convection_h(t_gas, t_hot, height, products, forced_h)
        return h * self.covered_area * (t_gas - t_hot)

    def cover_outer_loss(self, t_out: float) -> float:
        """Heat lost from the shard cover's outer face to ambient air and surroundings (W)."""
        return self.wall.outer_loss(t_out)

    def exchange(
        self,
        t_gas: float,
        t_hot: float,
        t_out: float,
        *,
        height: float,
        products: Products | None = None,
        forced_h: float = 0.0,
        t_chamber: float | None = None,
        t_surroundings: float | None = None,
        view_factor: float = 1.0,
    ) -> LidExchange:
        """Combined radiative and convective heat exchange across the partial shard lid."""
        t_rad = t_gas if t_chamber is None else t_chamber
        h_in = self.cover_convection_h(t_gas, t_hot, height, products, forced_h)
        q_conv = h_in * self.covered_area * (t_gas - t_hot)
        q_rad = self.cover_radiation(t_rad, t_hot, view_factor)
        q_out = self.cover_outer_loss(t_out)
        q_exh = self.exhaust_radiation(t_rad, 1.0, t_surroundings)
        surface = self.wall.outside.surface
        assert surface is not None
        h_out = surface.coefficient(t_out, self.t_ambient)
        return LidExchange(
            q_cover_rad=q_rad,
            q_cover_conv=q_conv,
            q_cover_in=q_rad + q_conv,
            q_cover_out=q_out,
            q_exhaust_rad=q_exh,
            q_total_loss=q_out + q_exh,
            h_cover_in=h_in,
            h_cover_out=h_out,
        )


def _shard_layer(material_id: str, thickness: float, void_fraction: float) -> Layer:
    """Construct the shard ``Layer`` from a cited library entry and optional void scaling."""
    m = material(material_id)
    if m.specific_heat is None:
        raise ValueError(f"{material_id}: no specific heat sourced in the material library")
    rho = si(parse_quantity(m.density), "kg/m**3")
    ts, cs = m.specific_heat.to_points()
    if m.kind == "dense_firebrick" and ts[0] > src.FIRED_CLAY_AT:
        ts, cs = (src.FIRED_CLAY_AT, *ts), (src.FIRED_CLAY_CP.value, *cs)
    cp = HeatCapacity(ts, cs)
    k = m.k
    if void_fraction > 0.0:
        solid_share = 1.0 - void_fraction
        rho *= solid_share
        k = Conductivity(k.temperatures, tuple(v * solid_share for v in k.values))
    return Layer(material_id, thickness, k, rho, cp)


def partial_lid(
    open_area: float,
    cover_share: float,
    thickness: float,
    *,
    t_ambient: float = 294.15,
    material_id: str = DEFAULT_SHARD_MATERIAL,
    layer: Layer | None = None,
    void_fraction: float = 0.0,
    emissivity_line: str = DEFAULT_EMISSIVITY_LINE,
    emissivity: Line | None = None,
    outer_emissivity: Line | None = None,
    characteristic_length: float | None = None,
    zone: int = 0,
    wall_name: str = "shard cover",
    exhaust_name: str = "exhaust port",
) -> PartialLid:
    """Build a :class:`PartialLid` splitting an open kiln top into a shard shield + exhaust port.

    ``open_area`` (m²), ``cover_share`` in ``(0, 1]``, and shard ``thickness`` (m) must be given
    explicitly so unprinted kiln geometry is never fabricated.
    """
    if open_area <= 0:
        raise ValueError("open_area must be positive")
    if not 0.0 < cover_share <= 1.0:
        raise ValueError("cover_share must lie in (0, 1]")
    if thickness <= 0:
        raise ValueError("thickness must be positive")
    if not 0.0 <= void_fraction < 1.0:
        raise ValueError("void_fraction must lie in [0, 1)")
    if characteristic_length is not None and characteristic_length <= 0:
        raise ValueError("characteristic_length must be positive")

    covered_area = open_area * cover_share
    exhaust_area = open_area * (1.0 - cover_share)
    if layer is None:
        shard_layer = _shard_layer(material_id, thickness, void_fraction)
        mat_label = material_id
    else:
        solid_share = 1.0 - void_fraction
        k_used = (
            Conductivity(
                layer.conductivity.temperatures,
                tuple(v * solid_share for v in layer.conductivity.values),
            )
            if void_fraction > 0.0
            else layer.conductivity
        )
        shard_layer = Layer(
            layer.name,
            thickness,
            k_used,
            layer.density * solid_share,
            layer.heat_capacity,
        )
        mat_label = layer.name

    hot_eps = line(emissivity_line) if emissivity is None else emissivity
    out_eps = hot_eps if outer_emissivity is None else outer_emissivity
    char_len = (
        0.5 * math.sqrt(covered_area / math.pi)
        if characteristic_length is None
        else characteristic_length
    )

    outer_surface = ShardOuterSurface(char_len, out_eps)
    outside = Outside("air", outer_surface, t_ambient)

    def cover_area(_x: float) -> float:
        return covered_area

    area_step = Step(
        name="Partial shard lid area split",
        value=f"{covered_area:.3f} m² covered ({cover_share:.0%}), "
        f"{exhaust_area:.3f} m² open exhaust ({1.0 - cover_share:.0%}) of {open_area:.3f} m²",
        formula="A_cover = f_cover·A_open; A_exhaust = (1 − f_cover)·A_open",
        inputs={
            "open_area": f"{open_area:.3f} m²",
            "cover_share": f"{cover_share:.1%}",
            "thickness": f"{thickness * 1e3:.1f} mm ({thickness / 0.0254:.2f} in)",
        },
        reference="02-plan.md §Singh (pp. 449–453); examples/archive/design2/singh-lowfire.yaml",
        note="open exhaust port modelled as a black opening at t_ambient (ADR 0017 H13); "
        "port placement isn't given in singh-lowfire.yaml",
    )
    prop_step = Step(
        name="Shard cover material & emissivity",
        value=f"{mat_label}, ρ = {shard_layer.density:.0f} kg/m³, "
        f"k(1000 K) = {shard_layer.conductivity.k(1000.0):.2f} W/(m·K), "
        f"ε(1273 K) = {float(hot_eps(np.array([1273.15]))[0]):.2f}",
        formula="ρ_eff = (1 − φ)·ρ_solid; k_eff(T) = (1 − φ)·k_solid(T); ε = f_hem·ε₀(T)",
        inputs={
            "material": mat_label,
            "void_fraction": f"{void_fraction:.1%}",
            "emissivity": f"{hot_eps.name} ({hot_eps.reference})",
            "outer L = A/P": f"{char_len:.3f} m",
        },
        reference=(
            f"{src.FIRED_CLAY_CP.reference}; {hot_eps.reference}; {src.HEMISPHERICAL.reference}"
        ),
        note=SHARD_NOTE,
    )
    wall = CellWall(
        name=wall_name,
        layers=(shard_layer,),
        area=cover_area,
        outside=outside,
        steps=(area_step, prop_step),
    )
    face = Face(wall_name, wall, hot_eps, zone=zone)
    exhaust = Opening(exhaust_name, "room")
    return PartialLid(
        open_area=open_area,
        cover_share=cover_share,
        thickness=thickness,
        covered_area=covered_area,
        exhaust_area=exhaust_area,
        wall=wall,
        emissivity=hot_eps,
        face=face,
        exhaust=exhaust,
        t_ambient=t_ambient,
        void_fraction=void_fraction,
        material_id=mat_label,
        characteristic_length=char_len,
        steps=(area_step, prop_step),
    )
