"""Reference-backed parametric kiln synthesis (``Design from Spec`` & ``Design Similar``)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

from kilndesigner.design2.loader import parse
from kilndesigner.v2.builder import BuilderDraft, BuilderWallLayer, yaml_from_draft
from kilndesigner.v2.reference_data import fact_span, facts_for, load_reference_dataset
from kilndesigner.v2.report import V2Report, design_spec_with_firing
from kilndesigner.v2.spec import KilnSpec, from_design

IN: float = 0.0254
CONE_ORDINAL_MAP: dict[str, float] = {
    "06": -5.0,
    "04": -3.0,
    "02": -1.0,
    "1": 1.0,
    "4": 4.0,
    "6": 6.0,
    "8": 8.0,
    "9": 9.0,
    "10": 10.0,
    "11": 11.0,
    "12": 12.0,
}


def _cone_num(label: str | None) -> float:
    if not label:
        return 10.0
    s = label.strip().upper().replace("CONE", "").strip()
    if s in CONE_ORDINAL_MAP:
        return CONE_ORDINAL_MAP[s]
    if s.startswith("0") and len(s) >= 2 and s[1:].isdigit():
        return 1.0 - float(int(s[1:]))
    try:
        return float(s)
    except ValueError:
        return 10.0


@dataclass(frozen=True)
class KilnDesignBrief:
    """User engineering requirements for synthesizing a new buildable kiln."""

    ware_volume_l: float
    target_cone: str = "10"
    fuel_kind: Literal[
        "electric", "propane", "natural_gas", "wood", "oil", "hybrid_electric_gas"
    ] = "propane"
    draft_kind: Literal["none", "updraft", "downdraft", "crossdraft", "catenary"] = "downdraft"
    atmosphere: Literal["oxidation", "reduction", "salt_soda"] = "reduction"
    max_outer_width_m: float | None = None
    target_firing_hours: float | None = None
    roof_preference: Literal["auto", "vault", "catenary", "dome", "flat"] = "auto"
    name: str = "Synthesized Kiln"


@dataclass(frozen=True)
class ReferencePrecedent:
    """One matching reference kiln from the 52-kiln catalog used to guide synthesis."""

    kiln_id: str
    name: str
    similarity_score: float
    shared_traits: tuple[str, ...]
    volume_m3: float | None
    fuel_kind: str
    draft_kind: str
    citation: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "kiln_id": self.kiln_id,
            "name": self.name,
            "similarity_score": round(self.similarity_score, 3),
            "shared_traits": list(self.shared_traits),
            "volume_m3": None if self.volume_m3 is None else round(self.volume_m3, 3),
            "fuel_kind": self.fuel_kind,
            "draft_kind": self.draft_kind,
            "citation": self.citation,
        }


@dataclass(frozen=True)
class SynthesizedKiln:
    """Complete synthesized ``schema: 2`` YAML, parsed spec, validated report, and precedents."""

    brief: KilnDesignBrief
    yaml_text: str
    spec: KilnSpec
    report: V2Report
    precedents: tuple[ReferencePrecedent, ...]
    design_rationale: tuple[dict[str, Any], ...]
    firing_summary: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.spec.name,
            "yaml_text": self.yaml_text,
            "report": self.report.to_dict(),
            "precedents": [p.to_dict() for p in self.precedents],
            "design_rationale": [dict(r) for r in self.design_rationale],
            "firing_summary": None if self.firing_summary is None else dict(self.firing_summary),
        }


@lru_cache(maxsize=1)
def _reference_index() -> list[dict[str, Any]]:
    data = load_reference_dataset()
    kilns_map = data.get("kilns", {})
    rows: list[dict[str, Any]] = []
    for kid, entry in sorted(kilns_map.items()):
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or kid)
        book = str(entry.get("book") or entry.get("reference") or "Olsen, The Kiln Book, 4th ed.")
        pages = str(entry.get("pages") or "").strip()
        citation = f"{book}, {pages}" if pages else book

        vol_m3: float | None = None
        for f in facts_for(kid, "chambers"):
            what = str(f.get("what", "")).lower()
            if "volume" in what or "capacity" in what:
                sp = fact_span(f, "m**3")
                if sp is not None:
                    vol_m3 = 0.5 * (sp[0] + sp[1])
                    break

        fuel = "wood"
        kl = (kid + " " + name).lower()
        if "electric" in kl:
            fuel = "electric"
        elif "coal" in kl:
            fuel = "coal"
        elif "oil" in kl:
            fuel = "oil"
        elif (
            any(
                k in kl
                for k in ("gas", "kit-", "car", "kahler", "updraft-test", "blakebrough-tasmania")
            )
            or "hybrid" in kl
            or "bowen" in kl
        ):
            fuel = "propane"

        draft = "downdraft"
        if fuel == "electric":
            draft = "none"
        elif "updraft" in kl or "bottle" in kl or "pompeii" in kl:
            draft = "updraft"
        elif any(
            k in kl
            for k in ("cross", "groundhog", "hog", "anagama", "bizen", "tamba", "tobe", "kyoto")
        ):
            draft = "crossdraft"
        elif "catenary" in kl:
            draft = "catenary"

        cone = "10"
        for f in facts_for(kid, "firings"):
            if "cone" in str(f.get("what", "")).lower() and f.get("value") is not None:
                cone = str(f.get("value")).strip()
                break

        rows.append(
            {
                "id": kid,
                "name": name,
                "fuel": fuel,
                "draft": draft,
                "cone": cone,
                "volume_m3": vol_m3,
                "citation": citation,
            }
        )
    return rows


def find_nearest_references(
    brief: KilnDesignBrief,
    top_k: int = 3,
) -> tuple[ReferencePrecedent, ...]:
    """Rank the 52 reference kilns by similarity to ``brief`` and return top ``top_k``."""
    target_vol_m3 = max(brief.ware_volume_l / 1000.0 / 0.55, 0.12)
    req_fuel = (
        "propane"
        if brief.fuel_kind == "hybrid_electric_gas"
        else ("propane" if brief.fuel_kind == "natural_gas" else brief.fuel_kind)
    )
    req_cone = _cone_num(brief.target_cone)

    scored: list[tuple[float, ReferencePrecedent]] = []
    for row in _reference_index():
        score = 0.0
        traits: list[str] = []
        if row["fuel"] == req_fuel:
            score += 0.40
            traits.append(f"same fuel ({req_fuel})")
        elif req_fuel in ("propane", "natural_gas") and row["fuel"] == "propane":
            score += 0.40
            traits.append("gas-fired precedent")
        elif row["fuel"] != "electric" and req_fuel != "electric":
            score += 0.12
            traits.append("fuel-fired masonry")

        if row["draft"] == brief.draft_kind:
            score += 0.25
            traits.append(f"matching {brief.draft_kind} draft")
        elif brief.draft_kind == "catenary" and row["draft"] == "downdraft":
            score += 0.14
            traits.append("downdraft vault thermal path")

        dc = abs(_cone_num(row["cone"]) - req_cone)
        cone_pts = max(0.0, 0.15 * (1.0 - dc / 8.0))
        score += cone_pts
        if dc <= 1.5:
            traits.append(f"Cone {row['cone']} thermal duty")

        if row["volume_m3"] is not None and row["volume_m3"] > 0:
            ratio = abs(math.log10(max(row["volume_m3"], 0.05) / target_vol_m3))
            vol_pts = max(0.0, 0.20 * (1.0 - ratio / 1.5))
            score += vol_pts
            if ratio < 0.35:
                traits.append(f"comparable volume ({row['volume_m3']:.2f} m³)")
        else:
            score += 0.05

        if not traits:
            traits.append("historical masonry precedent")

        scored.append(
            (
                score,
                ReferencePrecedent(
                    kiln_id=row["id"],
                    name=row["name"],
                    similarity_score=min(score, 1.0),
                    shared_traits=tuple(traits),
                    volume_m3=row["volume_m3"],
                    fuel_kind=row["fuel"],
                    draft_kind=row["draft"],
                    citation=row["citation"],
                ),
            )
        )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return tuple(item for _, item in scored[: max(1, top_k)])


def _build_synthesized_yaml(
    brief: KilnDesignBrief,
    inner_l: float,
    inner_w: float,
    wall_h: float,
    rise: float,
    roof_form: Literal["vault", "dome", "flat", "open"],
    roof_profile: str | None,
    wall_mat: str,
    wall_t: float,
    input_kw: float,
) -> str:
    cone_clean = str(brief.target_cone).strip() or "10"
    is_electric = brief.fuel_kind == "electric"
    is_hybrid = brief.fuel_kind == "hybrid_electric_gas"
    eff_draft = (
        "none"
        if is_electric
        else (
            "down"
            if brief.draft_kind in ("downdraft", "catenary")
            else ("cross" if brief.draft_kind == "crossdraft" else "up")
        )
    )
    eff_atmo = "reduction" if brief.atmosphere == "salt_soda" else brief.atmosphere
    layer = BuilderWallLayer(material=wall_mat, thickness_m=round(wall_t, 4), library=wall_mat)
    floor_layer = BuilderWallLayer(
        material=wall_mat, thickness_m=round(min(wall_t, 4.5 * IN), 4), library=wall_mat
    )

    flue_side = round(max(0.18, 0.25 * inner_w), 3)
    chm_h = round(max(3.0, 2.2 * (wall_h + rise)), 2)

    heating_kind: Literal["gas", "electric", "wood", "oil", "hybrid"] = (
        "electric"
        if is_electric
        else (
            "hybrid"
            if is_hybrid
            else (
                "wood"
                if brief.fuel_kind == "wood"
                else ("oil" if brief.fuel_kind == "oil" else "gas")
            )
        )
    )
    fuel_name: str | None = (
        None
        if is_electric
        else (
            "natural-gas"
            if brief.fuel_kind == "natural_gas"
            else (
                "propane"
                if brief.fuel_kind in ("propane", "hybrid_electric_gas")
                else brief.fuel_kind
            )
        )
    )

    restraint = (
        "mortared-masonry"
        if wall_mat in ("kaocrete-28-li", "kaolite-2800") or roof_profile == "catenary"
        else ("steel-frame" if is_electric else "tie-rods")
    )
    preset = (
        "box_electric"
        if is_electric
        else (
            "catenary"
            if roof_profile == "catenary"
            else ("dome" if roof_form == "dome" else "sprung_arch")
        )
    )
    slug = (
        "".join(c if c.isalnum() else "-" for c in brief.name.lower()).strip("-") or "synthesized"
    )

    draft = BuilderDraft(
        id=slug,
        name=brief.name,
        preset=preset,
        shape="rectangle",
        mode="user",
        units="metric",
        notes=(
            f"Synthesized for {brief.ware_volume_l:.0f} L ware, Cone {cone_clean}, "
            f"{brief.atmosphere} atmosphere"
        ),
        length_m=round(inner_l, 4),
        width_m=round(inner_w, 4),
        height_m=round(max(wall_h, 0.05), 4),
        roof_form=roof_form,
        roof_profile=roof_profile,
        roof_spans="across" if roof_form == "vault" else None,
        arch_rise_m=round(rise, 4) if roof_form in ("vault", "dome") else None,
        crown_height_m=round(wall_h, 4) if roof_form == "flat" else None,
        wall_layers=(layer,),
        crown_layers=(layer,),
        floor_layers=(floor_layer,),
        heating_kind=heating_kind,
        fuel_kind=fuel_name,
        burner_type="venturi" if heating_kind in ("gas", "hybrid") else None,
        burner_count=2 if heating_kind in ("gas", "hybrid") else None,
        burner_rating_w=(
            round((0.85 if is_hybrid else 1.0) * 0.5 * input_kw * 1000.0, 1)
            if heating_kind in ("gas", "hybrid")
            else None
        ),
        element_alloy="kanthal-a1" if heating_kind in ("electric", "hybrid") else None,
        element_power_w=(
            round((0.15 if is_hybrid else 1.0) * input_kw * 1000.0, 1)
            if heating_kind in ("electric", "hybrid")
            else None
        ),
        element_voltage_v=240.0 if heating_kind in ("electric", "hybrid") else None,
        element_faces=("left", "right", "front", "back")
        if heating_kind in ("electric", "hybrid")
        else (),
        chimney_height_m=None if is_electric else chm_h,
        chimney_width_m=None if is_electric else flue_side,
        chimney_depth_m=None if is_electric else flue_side,
        chimney_shape=None if is_electric else "rectangle",
        flue_width_m=None if is_electric else flue_side,
        flue_height_m=None if is_electric else flue_side,
        draft_kind=eff_draft,
        target_cone=cone_clean,
        firing_time_hr=brief.target_firing_hours,
        atmosphere=eff_atmo,
        restraint_by=restraint,
    )
    return yaml_from_draft(draft)


def synthesize_kiln(
    brief: KilnDesignBrief,
    *,
    run_firing: bool = True,
) -> SynthesizedKiln:
    """Synthesize a buildable ``KilnSpec``, find 3 reference precedents, and run analysis."""
    ware_m3 = max(float(brief.ware_volume_l) / 1000.0, 0.03)
    target_chamber_m3 = ware_m3 / 0.55
    is_electric = brief.fuel_kind == "electric"
    clearance = 0.0635 if is_electric else 0.1143  # 2.5 in electric / 4.5 in combustion

    if is_electric:
        wall_mat = "ifb-k26"
        wall_t = 4.5 * IN
    elif brief.atmosphere == "salt_soda" or brief.roof_preference == "dome":
        wall_mat = "kaocrete-28-li"
        wall_t = 6.0 * IN
    elif brief.fuel_kind in ("wood", "oil"):
        wall_mat = "firebrick-medium-duty-smithfield"
        wall_t = 9.0 * IN
    else:
        wall_mat = "ifb-k26"
        wall_t = 7.0 * IN

    side_cube = max((target_chamber_m3) ** (1.0 / 3.0), 0.38)
    inner_w = side_cube
    if brief.max_outer_width_m is not None:
        max_inner_w = max(0.35, float(brief.max_outer_width_m) - 2.0 * wall_t)
        inner_w = min(inner_w, max_inner_w)

    inner_l = max(inner_w * 1.15, math.sqrt(target_chamber_m3 / max(inner_w * 0.85, 0.3)))
    inner_w = max(inner_w, 2.0 * clearance + 0.25)
    wall_h = max(0.42, target_chamber_m3 / max(inner_w * inner_l, 0.12))

    # Roof geometry selection
    if brief.roof_preference == "catenary" or brief.draft_kind == "catenary":
        roof_form: Literal["vault", "dome", "flat", "open"] = "vault"
        roof_profile: str | None = "catenary"
        wall_h = 0.0
        rise = max(1.05 * inner_w, target_chamber_m3 / max(0.65 * inner_w * inner_l, 0.12))
    elif brief.roof_preference == "dome":
        roof_form = "dome"
        roof_profile = "sail-dome"
        rise = max(0.18, 0.28 * inner_w)
    elif brief.roof_preference == "flat" or is_electric:
        roof_form = "flat"
        roof_profile = None
        rise = 0.0
    else:
        roof_form = "vault"
        roof_profile = None
        rise = max(0.16, 0.25 * inner_w)

    # Initial power/burner sizing (Olsen Principle 1 for fuel, ~38 kW/m^3 for electric)
    if is_electric:
        base_kw = max(5.5, 38.0 * target_chamber_m3)
    else:
        base_kw = max(45.0, 530.0 * target_chamber_m3)
    if brief.target_firing_hours is not None and brief.target_firing_hours > 0.0:
        ref_h = 9.0 if is_electric else 8.0
        scale_h = min(max(ref_h / float(brief.target_firing_hours), 0.55), 2.2)
        base_kw *= scale_h

    precedents = find_nearest_references(brief, top_k=3)
    rationale: list[dict[str, Any]] = [
        {
            "parameter": "chamber_dimensions",
            "value": f"{inner_l:.2f} x {inner_w:.2f} m (wall h={wall_h:.2f} m, rise={rise:.2f} m)",
            "reason": (
                f"Sized for {brief.ware_volume_l:.0f} L ware at 55% stack packing + "
                f"{clearance * 1000:.0f} mm flame/shelf clearance"
                + (
                    f", constrained to <= {brief.max_outer_width_m:.2f} m outer width"
                    if brief.max_outer_width_m
                    else ""
                )
            ),
        },
        {
            "parameter": "lining_material",
            "value": f"{wall_mat} ({wall_t / IN:.1f} in)",
            "reason": f"Selected for Cone {brief.target_cone} {brief.atmosphere} atmosphere",
        },
        {
            "parameter": "heat_input",
            "value": f"{base_kw:.1f} kW",
            "reason": "Olsen Principle 1 chamber-volume thermal scaling"
            + (" for electric density" if is_electric else " (530 kW/m³)"),
        },
    ]

    yaml_text = _build_synthesized_yaml(
        brief, inner_l, inner_w, wall_h, rise, roof_form, roof_profile, wall_mat, wall_t, base_kw
    )
    spec = from_design(parse(yaml_text))
    report, firing = design_spec_with_firing(
        spec,
        run_firing=run_firing,
        resolve=True,
        n_rays=1_000,
    )

    # Single-step closed-loop heat adjustment if target_firing_hours was specified
    if (
        run_firing
        and firing is not None
        and len(firing.times) > 0
        and brief.target_firing_hours is not None
        and brief.fuel_kind in ("electric", "propane", "natural_gas", "hybrid_electric_gas")
    ):
        pred_h = float(firing.times[-1]) / 3600.0
        tgt_h = max(float(brief.target_firing_hours), 1.0)
        if abs(pred_h - tgt_h) / tgt_h > 0.22 and pred_h > 0.1:
            factor = min(max(pred_h / tgt_h, 0.50), 2.50)
            adj_kw = base_kw * factor
            yaml_text = _build_synthesized_yaml(
                brief,
                inner_l,
                inner_w,
                wall_h,
                rise,
                roof_form,
                roof_profile,
                wall_mat,
                wall_t,
                adj_kw,
            )
            spec = from_design(parse(yaml_text))
            report, firing = design_spec_with_firing(
                spec,
                run_firing=True,
                resolve=True,
                n_rays=1_000,
            )
            rationale.append(
                {
                    "parameter": "heat_input_tuned",
                    "value": f"{adj_kw:.1f} kW",
                    "reason": (
                        f"Adjusted from {base_kw:.1f} kW (predicted {pred_h:.1f} h -> "
                        f"target {tgt_h:.1f} h)"
                    ),
                }
            )

    firing_summary = None
    if firing is not None and len(firing.times) > 0:
        firing_summary = {
            "completed": firing.completed,
            "duration_s": round(float(firing.times[-1]), 1),
            "duration_h": round(float(firing.times[-1]) / 3600.0, 2),
            "peak_gas_k": round(float(firing.t_gas.max()), 1),
            "peak_setting_k": round(float(firing.t_setting.max()), 1),
            "fuel_kg": round(float(firing.fuel_kg), 2),
        }

    return SynthesizedKiln(
        brief=brief,
        yaml_text=yaml_text,
        spec=spec,
        report=report,
        precedents=precedents,
        design_rationale=tuple(rationale),
        firing_summary=firing_summary,
    )
