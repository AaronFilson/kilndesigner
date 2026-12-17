"""Thermal loss, twin-chimney cross-draft & stoked wood firing (multi-directional)."""

from __future__ import annotations

import math

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.firing import Charge, Region, SteadyLoss
from kilndesigner.resolved.multi_directional import MultiDirectionalGeometry, MultiDirectionalKiln
from kilndesigner.resolved.stoked import (
    Atmosphere,
    Drawn,
    Hearth,
    SettledPath,
    Stoked,
    StokedFiring,
)
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.units import si
from kilndesigner.v2.heat import draft, gas, ground

SOIL = ground.DRY
PIECES = 4


def regions(kiln: MultiDirectionalKiln) -> tuple[Region, ...]:
    """Fire-zone perimeter walls, crossing groin castable vaults, two fireboxes & ground."""
    g = MultiDirectionalGeometry.of(kiln)
    em = kiln.shell.brick_emissivity.number()
    w_mat = library.material(kiln.zone.material.text())
    r_mat = library.material(kiln.zone.roof_material.text())
    fl_mat = library.material(kiln.zone.floor_material.text())
    fb_mat = library.material(kiln.firebox.material.text())

    wall_area = max(0.5, 4.0 * g.size * g.wall_height - g.anagama_exit_area - g.groundhog_exit_area)
    roof_area = g.size * g.size * 1.25
    floor_area = g.size * g.size
    fb_area = (
        2.0 * (g.ana_fb_length + g.gh_fb_length) * g.wall_height
        + (g.ana_fb_width + g.gh_fb_width) * g.wall_height
    )
    earth = ground.EarthSurface(SOIL, 12.0 * 3600.0, floor_area)

    return (
        Region(
            "zone walls",
            w_mat,
            g.wall,
            lambda _x: wall_area,
            StillAirSurface("vertical", g.wall_height, em),
        ),
        Region(
            "crossing groin vaults",
            r_mat,
            g.roof_thickness,
            lambda _x: roof_area,
            StillAirSurface("facing_up", g.size, em),
        ),
        Region(
            "twin fireboxes",
            fb_mat,
            g.fb_wall,
            lambda _x: fb_area,
            StillAirSurface("vertical", g.wall_height, em),
        ),
        Region("fire-zone earth floor", fl_mat, g.floor_thickness, lambda _x: floor_area, earth),
    )


def steady_loss(kiln: MultiDirectionalKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def inside(kiln: MultiDirectionalKiln) -> tuple[Charge, ...]:
    fl_mat = library.material(kiln.zone.floor_material.text())
    if fl_mat.specific_heat is None:
        raise ValueError(f"{fl_mat.id} has no sourced specific heat")
    return ()


def stack(kiln: MultiDirectionalKiln) -> Stack:
    """Combined effective buoyancy column of equal-height anagama + groundhog chimneys."""
    g = MultiDirectionalGeometry.of(kiln)
    comb_a = g.anagama_exit_area + g.groundhog_exit_area
    eq_w = math.sqrt(comb_a)
    return Stack(
        g.chimney_height,
        eq_w,
        eq_w,
        library.material(kiln.chimneys.material.text()),
        g.chimney_wall,
        kiln.shell.brick_emissivity.number(),
        shared=0.5 * eq_w,
        shared_to=0.5 * g.wall_height,
        pieces=PIECES,
    )


def route(kiln: MultiDirectionalKiln) -> draft.Path:
    """Air intake through both orthogonal grates across fire zone to equal-height stacks."""
    g = MultiDirectionalGeometry.of(kiln)
    up = stack(kiln)
    in_a = max(0.08, 2.0 * (g.stoke_width * g.stoke_height + g.air_width * g.air_height))
    ins = draft.Intakes(
        (in_a * 0.45, in_a * 0.45),
        (in_a * 0.55, in_a * 0.55),
        "Dual anagama + groundhog firebox intakes",
    )
    grate_k = draft.bar_grate(max(0.02, g.grate_bar_size), g.grate_bar_size)
    tot_exit = g.anagama_exit_area + g.groundhog_exit_area
    elems = [
        draft.intakes(ins, g.total_grate_area, grate_k, 2),
        draft.duct(
            "fire-zone cross-draft", "chamber", g.size * 0.85, g.crown_height * 0.75, g.size
        ),
        draft.entrance("into dual chimneys", up.zones[0], tot_exit),
        *up.elements(0.25),
        draft.outlet("dual chimney tops", up.zones[-1], tot_exit),
    ]
    return draft.Path(tuple(elems), t_room=kiln.site.ambient.kelvin())


def wood(kiln: MultiDirectionalKiln) -> gas.Fuel:
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def hearth(kiln: MultiDirectionalKiln) -> Hearth:
    g = MultiDirectionalGeometry.of(kiln)
    area = 4.0 * g.size * g.wall_height + 2.0 * g.size * g.size
    open_plan = max(0.10, g.size * g.size - g.shelf_width * g.shelf_depth)
    edge = 2.0 * (2.0 * g.size + g.shelf_width + g.shelf_depth)
    return Hearth(
        area,
        g.chamber_volume,
        kiln.shell.brick_emissivity.number(),
        (open_plan, edge, g.crown_height),
    )


def stoker(kiln: MultiDirectionalKiln) -> Stoked:
    f = kiln.fire
    atm = Atmosphere(f.air_ratio.number(), f.reducing_ratio.number(), f.reduce_from.kelvin())
    return Stoked(
        regions(kiln),
        hearth(kiln),
        stack(kiln),
        route(kiln),
        wood(kiln),
        atm,
        kiln.site.ambient.kelvin(),
        inside(kiln),
    )


def wood_path(
    kiln: MultiDirectionalKiln, chamber: float, air_ratio: float | None = None
) -> SettledPath:
    g = MultiDirectionalGeometry.of(kiln)
    return stoked.settled_path(stoker(kiln), chamber, air_ratio, volume=g.chamber_volume)


def wood_settled(
    kiln: MultiDirectionalKiln, chamber: float, air_ratio: float | None = None
) -> Drawn:
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def fire(
    kiln: MultiDirectionalKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    limit_hours: float = 72.0,
) -> StokedFiring:
    pace_rate = si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace_rate if paced else None,
        limit_hours=limit_hours,
    )
