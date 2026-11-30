"""Heat-to-statics hot bridge: through-thickness wall thermal profiles from v2 firings.

Extracts per-face through-thickness node temperatures, layer thicknesses, and thickness-weighted
mean temperatures from a ``ZoneModel`` and ``Firing`` record (ADR 0017 / module review item 5).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np

from kilndesigner.v2.heat.firing import Firing
from kilndesigner.v2.heat.walls import CellWall
from kilndesigner.v2.heat.zone import Layout, ZoneModel, layout
from kilndesigner.working import Step


@dataclass(frozen=True)
class FaceThermalProfile:
    """Through-thickness thermal profile of one kiln face at a chosen instant."""

    face: str
    t_hot_k: float
    t_cold_k: float
    t_mean_k: float
    node_temps_k: tuple[float, ...]
    layer_means_k: tuple[float, ...]
    layer_thicknesses_m: tuple[float, ...]
    peak_time_s: float
    steps: tuple[Step, ...] = ()


def profile_for_wall(
    face_name: str,
    wall: CellWall,
    node_temps_k: Sequence[float],
    *,
    peak_time_s: float = 0.0,
) -> FaceThermalProfile:
    """Build a ``FaceThermalProfile`` from a ``CellWall`` and its ``(T_hot, *cells, T_out)`` slice.

    Raises ``ValueError`` if ``node_temps_k`` does not match ``wall.cells + 2`` finite temperatures
    or if ``peak_time_s`` is not finite.
    """
    if not math.isfinite(peak_time_s):
        raise ValueError(f"peak_time_s for face {face_name!r} must be finite, got {peak_time_s!r}")

    temps = np.asarray(node_temps_k, dtype=float)
    expected = wall.cells + 2
    if temps.ndim != 1 or len(temps) != expected:
        raise ValueError(
            f"wall {face_name!r} expects {expected} node temperatures "
            f"(hot face, {wall.cells} cells, outer face), got shape {temps.shape}"
        )
    if not np.all(np.isfinite(temps)):
        raise ValueError(f"wall {face_name!r} node temperatures must all be finite")

    t_hot_k = float(temps[0])
    t_cold_k = float(temps[-1])
    cells = temps[1:-1]

    layer_thicknesses: list[float] = []
    layer_means: list[float] = []
    layer_inputs: dict[str, str] = {}
    for i, layer in enumerate(wall.layers):
        mask = wall.owner == i
        dx_layer = wall.dx[mask]
        thickness = float(dx_layer.sum())
        mean = float(np.sum(cells[mask] * dx_layer) / thickness)
        layer_thicknesses.append(thickness)
        layer_means.append(mean)
        layer_inputs[f"layer {i + 1} ({layer.name})"] = (
            f"{mean - 273.15:.1f} °C ({thickness * 1e3:.1f} mm)"
        )

    t_mean_k = float(np.sum(cells * wall.dx) / wall.dx.sum())
    step = Step(
        name=f"Through-thickness thermal profile ({face_name})",
        value=(
            f"T_hot {t_hot_k - 273.15:.1f} °C, T_mean {t_mean_k - 273.15:.1f} °C, "
            f"T_cold {t_cold_k - 273.15:.1f} °C"
        ),
        formula="T_mean = Σ(T_cell · Δx) / ΣΔx over CellWall finite-volume cells",
        inputs={
            "thickness": f"{wall.thickness * 1e3:.1f} mm",
            "cells": str(wall.cells),
            "time": f"{peak_time_s / 3600.0:.2f} h",
            **layer_inputs,
        },
        reference="kilndesigner.v2.heat.walls.CellWall (ADR 0017 H8)",
    )
    return FaceThermalProfile(
        face=face_name,
        t_hot_k=t_hot_k,
        t_cold_k=t_cold_k,
        t_mean_k=t_mean_k,
        node_temps_k=tuple(float(x) for x in temps),
        layer_means_k=tuple(layer_means),
        layer_thicknesses_m=tuple(layer_thicknesses),
        peak_time_s=float(peak_time_s),
        steps=(step,),
    )


def _resolve_layout(model: ZoneModel, state_len: int) -> Layout:
    """Match a DAE vector length to ``layout(model, air_row=False|True)``."""
    lay_no_air = layout(model, air_row=False)
    if state_len == lay_no_air.size:
        return lay_no_air
    if model.path is not None:
        lay_with_air = layout(model, air_row=True)
        if state_len == lay_with_air.size:
            return lay_with_air
        raise ValueError(
            f"firing state length {state_len} does not match ZoneModel layout "
            f"({lay_no_air.size} or {lay_with_air.size})"
        )
    raise ValueError(
        f"firing state length {state_len} does not match ZoneModel layout ({lay_no_air.size})"
    )


def _with_note(profile: FaceThermalProfile, note: str) -> FaceThermalProfile:
    updated = tuple(step.model_copy(update={"note": note}) for step in profile.steps)
    return replace(profile, steps=updated)


def hot_profiles(
    model: ZoneModel,
    firing: Firing,
    *,
    at: Literal["peak", "end"] = "peak",
) -> dict[str, FaceThermalProfile]:
    """Extract per-face through-thickness thermal profiles from a ``ZoneModel`` and ``Firing``.

    When ``firing`` carries a 2-D ``states`` trajectory, ``at="peak"`` picks each face's sample
    with the highest hot-face temperature and ``at="end"`` picks the final sample. Standard
    ``Firing`` records retain only the final state vector ``firing.state``; in that case both
    ``"end"`` and ``"peak"`` use ``firing.state`` and record that provenance honestly in ``steps``.
    """
    if at not in ("peak", "end"):
        raise ValueError(f"at must be 'peak' or 'end', got {at!r}")

    states_attr = getattr(firing, "states", None)
    if states_attr is not None:
        states = np.asarray(states_attr, dtype=float)
        if states.ndim != 2 or states.shape[0] == 0:
            raise ValueError("firing.states must be a non-empty 2-D array")
        lay = _resolve_layout(model, int(states.shape[1]))
        times = np.asarray(firing.times, dtype=float)
        profiles: dict[str, FaceThermalProfile] = {}
        for face, (hot, _, out) in zip(model.faces, lay.walls, strict=True):
            idx = int(np.argmax(states[:, hot])) if at == "peak" else states.shape[0] - 1
            time_s = float(times[idx]) if idx < len(times) else 0.0
            note = (
                f"peak hot-face sample from firing.states at {time_s / 3600.0:.2f} h"
                if at == "peak"
                else f"end-of-firing sample from firing.states at {time_s / 3600.0:.2f} h"
            )
            prof = profile_for_wall(
                face.name, face.wall, states[idx, hot : out + 1].tolist(), peak_time_s=time_s
            )
            profiles[face.name] = _with_note(prof, note)
        return profiles

    state = np.asarray(firing.state, dtype=float)
    if state.ndim != 1 or len(state) == 0:
        raise ValueError("firing.state is empty; cannot extract wall thermal profiles")
    lay = _resolve_layout(model, len(state))
    time_s = float(firing.times[-1]) if len(firing.times) else 0.0
    note = (
        "extracted from firing.state at end of firing"
        if at == "end"
        else "extracted from firing.state (Firing stores end-of-firing state vector; "
        "full time-series wall history is not retained)"
    )
    out_profiles: dict[str, FaceThermalProfile] = {}
    for face, (hot, _, out) in zip(model.faces, lay.walls, strict=True):
        prof = profile_for_wall(
            face.name, face.wall, state[hot : out + 1].tolist(), peak_time_s=time_s
        )
        out_profiles[face.name] = _with_note(prof, note)
    return out_profiles
