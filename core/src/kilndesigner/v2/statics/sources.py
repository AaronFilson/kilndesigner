"""The sourced values v2's statics uses, each with its reference in `docs/research/`.

Nothing here is fitted to a reference kiln (ADR 0017, decision 4). A value with no source is
carried as a band, or as a stand-in the user decided, and the working says so.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from kilndesigner.library import Material, material
from kilndesigner.units import Q_, parse_quantity, si
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.working import Step

_library_material = material


@dataclass(frozen=True)
class Sourced:
    """A value (SI) with where it comes from, and a note when it is a stand-in or flagged."""

    value: float
    reference: str
    note: str | None = None


PSI = si(Q_(1, "psi"), "Pa")

MU_COLD = Sourced(
    0.60,
    "BIA TN 31A: 'at least 0.60' between the units of a brick masonry arch (flat-roofs.md "
    "§2.2); Oliveira et al. 2021: 30.9° on dry refractory joints at 20 °C, μ 0.60 "
    "(mortar-and-brick-strength.md S1)",
)
MU_HOT = Sourced(
    0.50,
    "Oliveira et al. 2021: 26.5° at 300 °C, the lowest of their 300–900 °C tests, μ 0.50 "
    "(mortar-and-brick-strength.md S1)",
    "measured on dense alumina-spinel brick; IFB and fireclay weren't tested, so for them it is "
    "flagged, not claimed",
)
MU_SUPPORT_NOTE = (
    "brick on steel, earth or concrete: no friction coefficient is sourced (flat-roofs.md §2.4: "
    "'NOT FOUND'), so it is carried as a band from 0 (frictionless) to the masonry's own value"
)

C16_IFB = Sourced(
    10 * PSI,
    "ASTM C16 hot load for insulating firebrick, 10 psi held 1½ h: Morgan K-23 0 and 0.3 %, "
    "K-25 0 and 0.1 % at 2000 and 2200 °F (morgan-k-ifb-sheets.md §5; refractory-bearing.md)",
    "a stand-in for IFB's hot crushing strength, which no source gives (the user's decision, "
    "2026-11-10); real hot crushing and creep data are to be found",
)
C16_DENSE = Sourced(
    25 * PSI,
    "ASTM C16-03 §7.1: 'Apply a load of 25 psi (172 kPa)', the load its schedules hold dense "
    "brick at for 1½ h; the library's classes by their makers' C16 results, Alsey (rev. 2019): "
    "Pilot D.P. super duty 1.3 %, Jet D.P. high duty 1.3 %, Smithfield medium duty 6.8 % at "
    "2640 °F (Schedule 3); NBS Technologic Paper 279 (Geller 1925): 25 psi at 1,350 °C for 1½ h, "
    "43 brands 0.35–8.6 % (refractory-bearing.md B6)",
    "a stand-in for dense firebrick's hot crushing strength, which no source gives, on the same "
    "footing as IFB's 10 psi (the user's decision, 2026-11-10): the load the brick carries in "
    "ASTM C16, a lower bound on its strength; real hot crushing and creep data are to be found",
)

COURSE = Sourced(
    si(Q_(2.5, "inch"), "m"),
    "Olsen, The Kiln Book, 4th ed., pp.19–20: the 9 × 4½ × 2½ in brick, laid flat in 2½ in "
    "courses (kiln-reference.md)",
    "the design file gives no course height; the courses are evened to the springline",
)


IFB_GROWTH = Sourced(
    0.008,
    "IFB 0.5–0.7 % reversible to about 1000 °C (Morgan JM and TJM, H.S. Walsh class 26; "
    "thermal-properties.md §2.1), 0.7–0.8 % at most (Morgan K-23, K-25, K-26, 2025; "
    "morgan-k-ifb-sheets.md §7)",
    "the band 0.5–0.8 %, the ring taken at its hot face's temperature throughout (more growth than "
    "a ring cooler outside: the cautious end for the frame) until v2's heat model gives its mean",
)
IFB_GROWTH_LOW = 0.005
FIRECLAY_GROWTH = Sourced(
    3 / 32 / 12,
    "fireclay brick 3/32 in a foot from room temperature to 2400 °F, the makers' expansion "
    "allowance (Brosnan, refractory-movement-and-mortar.md §1.1.1 [M1]); half is enough, the "
    "joints taking the rest (Bhatia [M2])",
    "the band 3/64 to 3/32 in a foot; the cautious end for the frame is the whole",
)


def growth(material_id: str) -> tuple[float, float, Sourced] | None:
    """The reversible strain of a ring of this material at full temperature: (low, high, source),
    or None where no source gives one (castables, building brick, stone)."""
    kind = material(material_id).kind
    if kind == "insulating_firebrick":
        return IFB_GROWTH_LOW, IFB_GROWTH.value, IFB_GROWTH
    if kind == "dense_firebrick":
        return FIRECLAY_GROWTH.value / 2, FIRECLAY_GROWTH.value, FIRECLAY_GROWTH
    return None


def density(material_id: str) -> float:
    """kg/m³, from the materials library."""
    return si(parse_quantity(material(material_id).density), "kg/m**3")


def density_reference(material_id: str) -> str:
    m: Material = material(material_id)
    return f"materials.yaml {material_id}: {m.density} ({m.source})"


def crushing(material_id: str) -> Sourced | None:
    """The hot crushing stand-in for a material, by its kind: IFB C16's 10 psi, the user's
    decision; dense firebrick C16's 25 psi, on the same footing; any other: none (Heyman's
    unlimited compression)."""
    kind = material(material_id).kind
    if kind == "insulating_firebrick":
        return C16_IFB
    if kind == "dense_firebrick":
        return C16_DENSE
    return None


ON_STAND_IN = (
    "the brick's hot crushing strength: no admissible state hot with the crushing stand-ins at "
    "every joint, one with compression unlimited. The stand-ins are loads the brick carries in "
    "ASTM C16, lower bounds on its hot strength, so the verdict rests on a strength no source "
    "gives and isn't given (ADR 0009); real hot crushing and creep data, and the masonry's "
    "temperature through its thickness, are to decide it"
)
"""Why a hot verdict that rests on the crushing stand-ins alone isn't given."""


# --- through-thickness thermal profile bridge (ADR 0017 / module review item 5) ------------------

_T_REF_IFB_K = 293.15  # 20 °C reference for IFB linear CTE
_IFB_ALPHA_DEFAULT = 5.4e-6  # /K: Morgan K-23 (3.0e-6 /°F) & Brosnan Table 8 (K-IFB §7)
_IFB_ALPHA: dict[str, float] = {
    "ifb-k25": 3.1e-6 * 9.0 / 5.0,  # 5.58e-6 /K: Morgan K-25 sheet (morgan-k-ifb-sheets.md §7)
}

# HWI 2005 Handbook Fig. 3.4 (PR-7, PDF p.39): high-duty and superduty fireclay reversible linear
# thermal expansion (hwi-figures-properties.md §3.2, §3.4), 70 °F (0) to 2400 °F (3/32 in/ft)
_FIRECLAY_CURVE_F: tuple[tuple[float, float], ...] = (
    (70.0, 0.0),
    (200.0, 0.0005),
    (400.0, 0.0013),
    (600.0, 0.0020),
    (800.0, 0.0027),
    (1000.0, 0.0033),
    (1200.0, 0.0040),
    (1400.0, 0.0046),
    (1600.0, 0.0052),
    (1800.0, 0.0059),
    (2000.0, 0.0065),
    (2200.0, 0.0071),
    (2382.0, 0.0077),
    (2400.0, FIRECLAY_GROWTH.value),
)
_FIRECLAY_CURVE_K = tuple((tf - 32.0) * 5.0 / 9.0 + 273.15 for tf, _ in _FIRECLAY_CURVE_F)
_FIRECLAY_CURVE_STRAIN = tuple(s for _, s in _FIRECLAY_CURVE_F)

_C16_IFB_MAX_K = si(Q_(2200.0, "degF"), "K")  # Morgan K-23 / K-25 C16 ceiling (2200 °F)
_C16_DENSE_MAX_K = si(Q_(2640.0, "degF"), "K")  # ASTM C16 Schedule 3 ceiling (2640 °F)


def _weighted_profile(
    node_temps_k: Sequence[float],
    thicknesses: Sequence[float] | None,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Validate a through-thickness temperature profile and optional thickness weights."""
    temps = np.asarray(node_temps_k, dtype=float)
    if temps.ndim != 1 or len(temps) == 0:
        raise ValueError("node_temps_k must be a non-empty 1-D sequence")
    if not np.all(np.isfinite(temps)):
        raise ValueError("node_temps_k must contain only finite temperatures")
    if thicknesses is None:
        return temps, np.ones(len(temps), dtype=float)
    weights = np.asarray(thicknesses, dtype=float)
    if weights.ndim != 1 or len(weights) != len(temps):
        raise ValueError("thicknesses must match the length of node_temps_k")
    if not np.all(np.isfinite(weights)) or np.any(weights <= 0.0):
        raise ValueError("thicknesses must be positive and finite")
    return temps, weights


def profile_growth(
    material: str,
    node_temps_k: Sequence[float],
    thicknesses: Sequence[float] | None = None,
) -> tuple[float, Step]:
    """Thickness-weighted reversible thermal expansion strain from a temperature profile.

    Replaces uniform hot-face growth (``IFB_GROWTH`` / ``FIRECLAY_GROWTH``) with the
    thickness-weighted integral over the wall's through-thickness temperatures. Raises
    ``NotModelledError`` for material classes with no sourced reversible expansion (e.g.
    castables, building brick, stone).
    """
    temps, weights = _weighted_profile(node_temps_k, thicknesses)
    mat = _library_material(material)
    t_mean_k = float(np.sum(temps * weights) / np.sum(weights))
    t_hot_k, t_cold_k = float(temps[0]), float(temps[-1])

    if mat.kind == "dense_firebrick":
        strains = np.interp(temps, _FIRECLAY_CURVE_K, _FIRECLAY_CURVE_STRAIN)
        strain = float(np.sum(strains * weights) / np.sum(weights))
        note = (
            "Bhatia [M2]: half the theoretical expansion is enough in practice, "
            "joints taking the rest"
        )
        if np.any(temps > _FIRECLAY_CURVE_K[-1]):
            note += "; nodes above 2400 °F (1316 °C) clamped at the sourced 3/32 in/ft ceiling"
        return strain, Step(
            name=f"Through-thickness thermal growth ({material})",
            value=f"{strain * 100:.3f} % ({strain * 12:.3f} in/ft)",
            formula="ε_bar = Σ(ε(T_i) · w_i) / Σw_i over HWI Fig. 3.4 fireclay curve",
            inputs={
                "t_hot": f"{t_hot_k - 273.15:.1f} °C",
                "t_mean": f"{t_mean_k - 273.15:.1f} °C",
                "t_cold": f"{t_cold_k - 273.15:.1f} °C",
                "hot_face_strain": f"{float(strains[0]) * 100:.3f} %",
            },
            reference=(
                f"{FIRECLAY_GROWTH.reference}; HWI 2005 Handbook Fig. 3.4 "
                "(hwi-figures-properties.md §3.2)"
            ),
            note=note,
        )

    if mat.kind == "insulating_firebrick":
        alpha = _IFB_ALPHA.get(material, _IFB_ALPHA_DEFAULT)
        strains = np.clip(alpha * np.maximum(temps - _T_REF_IFB_K, 0.0), 0.0, IFB_GROWTH.value)
        strain = float(np.sum(strains * weights) / np.sum(weights))
        return strain, Step(
            name=f"Through-thickness thermal growth ({material})",
            value=f"{strain * 100:.3f} %",
            formula="ε_bar = Σ(min(α · max(T_i − 293.15 K, 0), ε_max) · w_i) / Σw_i",
            inputs={
                "alpha": f"{alpha:.2e} /K",
                "t_hot": f"{t_hot_k - 273.15:.1f} °C",
                "t_mean": f"{t_mean_k - 273.15:.1f} °C",
                "t_cold": f"{t_cold_k - 273.15:.1f} °C",
                "hot_face_strain": f"{float(strains[0]) * 100:.3f} %",
            },
            reference=(
                f"{IFB_GROWTH.reference}; morgan-k-ifb-sheets.md §7; "
                "refractory-movement-and-mortar.md §1.1.4"
            ),
            note=(
                "linear CTE used because HWI draws no curve for IFB "
                "(refractory-movement-and-mortar.md §1.1); capped at IFB_GROWTH (0.8 %)"
            ),
        )

    raise NotModelledError(
        f"no sourced reversible thermal expansion for {material!r} ({mat.kind}); "
        "not fabricated (ADR 0017)"
    )


def profile_crushing_limit(
    material: str,
    node_temps_k: Sequence[float],
    thicknesses: Sequence[float] | None = None,
) -> tuple[float | None, Step]:
    """Cooler-backing crushing strength limit (Pa) following HWI UR-19, or ``None`` when unprinted.

    Per HWI 2005 Handbook UR-19 (``hwi-handbook.md`` §3.5), masonry loads transfer to the cooler
    backing when the hot face softens. Because no source prints a temperature-dependent hot
    crushing strength curve ``σ_c(T)`` (``refractory-bearing.md``), materials without a sourced
    ASTM C16 load (or walls whose coolest node exceeds the C16 test ceiling) return ``None``
    honestly rather than inventing numbers; IFB and dense firebrick with a cooler backing within
    the C16 test ceiling return their C16 lower-bound stand-in with an explicit provenance ``Step``.
    """
    temps, weights = _weighted_profile(node_temps_k, thicknesses)
    mat = _library_material(material)
    stand_in = crushing(material)
    t_hot_k = float(temps[0])
    t_cold_k = float(temps[-1])
    t_cool_k = float(np.min(temps))
    t_mean_k = float(np.sum(temps * weights) / np.sum(weights))

    if stand_in is None:
        return None, Step(
            name=f"Through-thickness crushing limit ({material})",
            value="not modelled (no printed hot crushing strength or ASTM C16 load)",
            inputs={
                "kind": mat.kind,
                "t_hot": f"{t_hot_k - 273.15:.1f} °C",
                "t_mean": f"{t_mean_k - 273.15:.1f} °C",
                "t_cold": f"{t_cold_k - 273.15:.1f} °C",
            },
            reference=(
                "docs/research/refractory-bearing.md; HWI 2005 Handbook UR-19 "
                "(hwi-handbook.md §3.5)"
            ),
            note=(
                f"no hot crushing strength or ASTM C16 test load is printed for {material!r} "
                f"({mat.kind}); limit is returned as None rather than guessed (ADR 0009 / ADR 0017)"
            ),
        )

    t_c16_max = _C16_IFB_MAX_K if mat.kind == "insulating_firebrick" else _C16_DENSE_MAX_K
    cooler_share = float(np.sum(weights[temps <= t_c16_max]) / np.sum(weights))

    if t_cool_k > t_c16_max:
        return None, Step(
            name=f"Through-thickness crushing limit ({material})",
            value=f"not modelled above {t_c16_max - 273.15:.0f} °C",
            inputs={
                "t_hot": f"{t_hot_k - 273.15:.1f} °C",
                "t_mean": f"{t_mean_k - 273.15:.1f} °C",
                "t_cool": f"{t_cool_k - 273.15:.1f} °C",
                "c16_ceiling": f"{t_c16_max - 273.15:.0f} °C",
            },
            reference=f"{stand_in.reference}; HWI 2005 Handbook UR-19 (hwi-handbook.md §3.5)",
            note=(
                f"even the coolest node ({t_cool_k - 273.15:.1f} °C) exceeds the ASTM C16 test "
                f"ceiling ({t_c16_max - 273.15:.0f} °C); no hot crushing data is printed above it"
            ),
        )

    return stand_in.value, Step(
        name=f"Through-thickness crushing limit ({material})",
        value=(
            f"{stand_in.value / PSI:.0f} psi ({stand_in.value / 1e3:.1f} kPa) "
            "C16 cooler-backing lower bound"
        ),
        formula=(
            "σ_limit = σ_C16 when min(T) ≤ T_C16,max (HWI UR-19 load transfer to cooler backing)"
        ),
        inputs={
            "t_hot": f"{t_hot_k - 273.15:.1f} °C",
            "t_mean": f"{t_mean_k - 273.15:.1f} °C",
            "t_cool": f"{t_cool_k - 273.15:.1f} °C",
            "cooler_share": f"{cooler_share:.0%}",
            "c16_ceiling": f"{t_c16_max - 273.15:.0f} °C",
        },
        reference=f"{stand_in.reference}; HWI 2005 Handbook UR-19 (hwi-handbook.md §3.5)",
        note=(
            f"{stand_in.note}; HWI UR-19 states the principle without σ_c(T) numbers, so the "
            "C16 load is kept honestly as the cooler-backing lower bound"
        ),
    )
