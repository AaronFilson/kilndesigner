// Structured visual form editor and shared preset/layer helpers for schema: 2 kilns.
import type { V2BuilderDraft, V2BuilderWallLayer } from "@kilndesigner/api-client";
import { useEffect, useId, useState } from "react";

import { extractV2BuilderDraft, renderV2BuilderYaml } from "../api";
import { ErrorAlert } from "./Problems";

export interface KilnPresetOption {
  id: string;
  label: string;
  summary: string;
  shape: V2BuilderDraft["shape"];
}

export const KILN_PRESETS: readonly KilnPresetOption[] = [
  {
    id: "sprung_arch",
    label: "Sprung Arch",
    summary: "Rectangular chamber with vaulted arch roof and buckstay steel frame.",
    shape: "rectangle",
  },
  {
    id: "catenary",
    label: "Catenary Arch",
    summary: "Self-supporting catenary vault with minimal horizontal thrust.",
    shape: "rectangle",
  },
  {
    id: "box_electric",
    label: "Box Electric",
    summary: "Front-loading rectangular electric kiln with flat roof and coiled elements.",
    shape: "rectangle",
  },
  {
    id: "round_electric",
    label: "Round Electric",
    summary: "Top-loading circular electric kiln with tension bands.",
    shape: "circle",
  },
  {
    id: "dome",
    label: "Dome",
    summary: "Circular domed masonry or castable kiln with circular steel bands.",
    shape: "circle",
  },
  {
    id: "car_kiln",
    label: "Car Kiln",
    summary: "Shuttle / car kiln with rolled hearth car and vaulted roof.",
    shape: "rectangle",
  },
];

export const SHAPES: readonly V2BuilderDraft["shape"][] = [
  "rectangle",
  "circle",
  "polygon",
  "oval",
  "outline",
];

export const ROOF_FORMS: readonly V2BuilderDraft["roof_form"][] = [
  "vault",
  "dome",
  "flat",
  "open",
];

export const ROOF_PROFILES: readonly string[] = [
  "circular-segment",
  "semicircle",
  "catenary",
  "pointed",
  "stilted",
  "round-head-on-legs",
  "two-arc",
  "sail-dome",
  "dome-on-level-walls",
  "dome-on-round-plan",
  "flat",
  "teardrop",
  "ogive",
  "points",
];

export const HEATING_KINDS: readonly V2BuilderDraft["heating_kind"][] = [
  "gas",
  "electric",
  "wood",
  "oil",
  "hybrid",
  "solid",
  "none",
];

export const FUEL_KINDS: readonly string[] = [
  "propane",
  "natural-gas",
  "wood",
  "oil",
  "butane",
  "lp",
  "coal",
  "charcoal",
  "sawdust",
];

export const BURNER_TYPES: readonly string[] = ["venturi", "atmospheric", "forced", "power"];

export const ELEMENT_FACES: readonly string[] = [
  "front",
  "back",
  "left",
  "right",
  "floor",
  "wall",
];

export const DRAFT_KINDS: readonly string[] = [
  "down",
  "up",
  "cross",
  "climbing",
  "tunnel",
  "multi-directional",
  "muffle",
  "none",
];

export const ATMOSPHERES: readonly string[] = ["oxidation", "reduction", "neutral", "varied"];

export const RESTRAINTS: readonly string[] = [
  "steel-frame",
  "iron-bands",
  "tie-rods",
  "bracing",
  "building-frame",
  "buttresses",
  "battered-walls",
  "mortared-masonry",
  "earth",
  "hillside",
  "wedges",
  "end-wall",
  "not-shown",
];

export const SHELL_FINISHES: readonly string[] = [
  "painted",
  "oxidised-steel",
  "rolled-steel-sheet",
  "bare-brick",
  "plastered",
  "earth",
];

export const LAYER_ROLES: readonly string[] = ["face", "ring", "load", "insulation"];

const DEFAULT_WALL_LAYERS: V2BuilderWallLayer[] = [
  { material: "ifb-k23", thickness_m: 0.114, role: "face", library: "ifb-k23", mix: null },
  // The library's own id: a name it does not have draws and prices, then fails the firing
  {
    material: "kaowool-blanket-8pcf",
    thickness_m: 0.05,
    role: "insulation",
    library: "kaowool-blanket-8pcf",
    mix: null,
  },
];

const DEFAULT_CROWN_LAYERS: V2BuilderWallLayer[] = [
  { material: "ifb-k23", thickness_m: 0.114, role: "face", library: "ifb-k23", mix: null },
];

const DEFAULT_FLOOR_LAYERS: V2BuilderWallLayer[] = [
  { material: "ifb-k23", thickness_m: 0.114, role: "face", library: "ifb-k23", mix: null },
];

function cloneLayers(layers: readonly V2BuilderWallLayer[]): V2BuilderWallLayer[] {
  return layers.map((la) => ({ ...la }));
}

/** Build a complete schema-2 builder draft pre-configured for one of the 6 kiln presets. */
export function createDraftForPreset(
  presetId: string,
  overrides: Partial<V2BuilderDraft> = {},
): V2BuilderDraft {
  const base: V2BuilderDraft = {
    id: "custom-kiln",
    name: "Custom Kiln",
    preset: presetId,
    shape: "rectangle",
    mode: "user",
    units: "metric",
    notes: "",
    follows: null,
    length_m: 0.9,
    width_m: 0.7,
    diameter_m: null,
    sides: null,
    height_m: 0.9,
    roof_form: "vault",
    roof_profile: "circular-segment",
    roof_spans: "across",
    arch_rise_m: 0.14,
    crown_height_m: null,
    is_car_kiln: false,
    wall_layers: cloneLayers(DEFAULT_WALL_LAYERS),
    crown_layers: cloneLayers(DEFAULT_CROWN_LAYERS),
    floor_layers: cloneLayers(DEFAULT_FLOOR_LAYERS),
    heating_kind: "gas",
    fuel_kind: "propane",
    burner_type: "venturi",
    burner_model: null,
    burner_count: 2,
    burner_rating_w: null,
    burner_pressure_pa: null,
    element_alloy: null,
    element_power_w: null,
    element_voltage_v: null,
    element_current_a: null,
    element_breaker_a: null,
    element_count: null,
    element_faces: [],
    chimney_height_m: 3.0,
    chimney_width_m: 0.23,
    chimney_depth_m: 0.23,
    chimney_diameter_m: null,
    chimney_shape: "rectangle",
    flue_width_m: 0.2,
    flue_height_m: 0.2,
    flue_area_m2: null,
    draft_kind: "down",
    target_cone: "10",
    target_temp_c: null,
    target_rate_c_per_hr: 60,
    firing_time_hr: null,
    atmosphere: "reduction",
    restraint_by: "steel-frame",
    shell_finish: null,
    ambient_temp_c: null,
    elevation_m: null,
    door_width_m: null,
    door_height_m: null,
    bag_wall_height_m: null,
    bag_wall_thickness_m: null,
    firebox_width_m: null,
    firebox_length_m: null,
  };

  let presetDraft = base;
  switch (presetId) {
    case "catenary":
      presetDraft = {
        ...base,
        length_m: 1.0,
        width_m: 0.9,
        height_m: 0.0,
        roof_form: "vault",
        roof_profile: "catenary",
        arch_rise_m: 1.1,
        restraint_by: "bracing",
      };
      break;
    case "box_electric":
      presetDraft = {
        ...base,
        length_m: 0.6,
        width_m: 0.6,
        height_m: 0.7,
        roof_form: "flat",
        roof_profile: "flat",
        roof_spans: null,
        arch_rise_m: null,
        crown_height_m: 0.7,
        heating_kind: "electric",
        fuel_kind: null,
        burner_type: null,
        burner_count: null,
        element_alloy: "kanthal-a1",
        element_power_w: 9600,
        element_voltage_v: 240,
        element_count: 6,
        element_faces: ["left", "right", "back"],
        chimney_height_m: null,
        chimney_width_m: null,
        chimney_depth_m: null,
        chimney_shape: null,
        flue_width_m: null,
        flue_height_m: null,
        draft_kind: "none",
        target_cone: "6",
        atmosphere: "oxidation",
        restraint_by: "steel-frame",
      };
      break;
    case "round_electric":
      presetDraft = {
        ...base,
        shape: "circle",
        length_m: null,
        width_m: null,
        diameter_m: 0.6,
        height_m: 0.68,
        roof_form: "flat",
        roof_profile: "flat",
        roof_spans: null,
        arch_rise_m: null,
        crown_height_m: 0.68,
        heating_kind: "electric",
        fuel_kind: null,
        burner_type: null,
        burner_count: null,
        element_alloy: "kanthal-a1",
        element_power_w: 7200,
        element_voltage_v: 240,
        element_count: 6,
        element_faces: ["wall"],
        chimney_height_m: null,
        chimney_width_m: null,
        chimney_depth_m: null,
        chimney_shape: null,
        flue_width_m: null,
        flue_height_m: null,
        draft_kind: "none",
        target_cone: "6",
        atmosphere: "oxidation",
        restraint_by: "iron-bands",
      };
      break;
    case "dome":
      presetDraft = {
        ...base,
        shape: "circle",
        length_m: null,
        width_m: null,
        diameter_m: 1.0,
        height_m: 0.7,
        roof_form: "dome",
        roof_profile: "dome-on-round-plan",
        roof_spans: null,
        arch_rise_m: 0.4,
        heating_kind: "wood",
        fuel_kind: "wood",
        burner_type: null,
        burner_count: null,
        chimney_height_m: 3.5,
        chimney_width_m: null,
        chimney_depth_m: null,
        chimney_diameter_m: 0.25,
        chimney_shape: "circle",
        restraint_by: "iron-bands",
      };
      break;
    case "car_kiln":
      presetDraft = {
        ...base,
        length_m: 1.4,
        width_m: 0.9,
        height_m: 1.0,
        arch_rise_m: 0.18,
        is_car_kiln: true,
        burner_count: 4,
        chimney_height_m: 3.5,
      };
      break;
    default:
      break;
  }

  return {
    ...presetDraft,
    ...overrides,
  };
}

export function parseOptionalNumber(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const num = Number(trimmed);
  return Number.isFinite(num) ? num : null;
}

export function parsePositiveInt(raw: string): number | null {
  const num = parseOptionalNumber(raw);
  return num !== null && num > 0 ? Math.round(num) : null;
}

/** Shared editable lining layer list (`wall_layers`, `crown_layers`, or `floor_layers`). */
export function LayerListEditor({
  title,
  layers,
  onChange,
}: {
  title: string;
  layers: V2BuilderWallLayer[];
  onChange: (next: V2BuilderWallLayer[]) => void;
}) {
  const baseId = useId();
  const singular = title.toLowerCase().replace(/ layers?$/, "");

  const updateLayer = (index: number, patch: Partial<V2BuilderWallLayer>) => {
    onChange(layers.map((layer, idx) => (idx === index ? { ...layer, ...patch } : layer)));
  };

  const removeLayer = (index: number) => {
    onChange(layers.filter((_, idx) => idx !== index));
  };

  const addLayer = () => {
    onChange([
      ...layers,
      {
        material: "ifb-k23",
        thickness_m: 0.114,
        role: layers.length === 0 ? "face" : "insulation",
        library: "ifb-k23",
        mix: null,
      },
    ]);
  };

  return (
    <div className="layers">
      <div className="toolbar">
        <strong>{title}</strong>
        <button type="button" className="secondary" onClick={addLayer}>
          Add {singular} layer
        </button>
      </div>
      {layers.length === 0 ? (
        <p className="muted">No {singular} layers defined.</p>
      ) : (
        layers.map((layer, idx) => (
          <div key={`${baseId}-${idx}`} className="layer-row">
            <label className="field" htmlFor={`${baseId}-mat-${idx}`}>
              <span>Material</span>
              <input
                id={`${baseId}-mat-${idx}`}
                type="text"
                value={layer.material}
                onChange={(e) =>
                  updateLayer(idx, { material: e.target.value, library: e.target.value || null })
                }
              />
            </label>
            <label className="field" htmlFor={`${baseId}-thick-${idx}`}>
              <span>Thickness (m)</span>
              <input
                id={`${baseId}-thick-${idx}`}
                type="number"
                min="0.001"
                step="0.005"
                value={layer.thickness_m}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  if (Number.isFinite(val)) {
                    updateLayer(idx, { thickness_m: val });
                  }
                }}
              />
            </label>
            <div className="layer-tools">
              <label className="field" htmlFor={`${baseId}-role-${idx}`}>
                <span>Role</span>
                <select
                  id={`${baseId}-role-${idx}`}
                  value={layer.role ?? ""}
                  onChange={(e) => updateLayer(idx, { role: e.target.value || null })}
                >
                  <option value="">auto</option>
                  {LAYER_ROLES.map((role) => (
                    <option key={role} value={role}>
                      {role}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                className="secondary"
                aria-label={`Remove ${singular} layer ${idx + 1}`}
                onClick={() => removeLayer(idx)}
              >
                Remove
              </button>
            </div>
          </div>
        ))
      )}
    </div>
  );
}

/** Shared chamber shape, dimensions, and roof controls used by both KilnFormEditor and KilnWizard. */
export function ChamberDimensionFields({
  draft,
  updateDraft,
}: {
  draft: V2BuilderDraft;
  updateDraft: (patch: Partial<V2BuilderDraft>) => void;
}) {
  const id = useId();
  const isRound = draft.shape === "circle" || draft.shape === "polygon";

  return (
    <div className="builder-grid">
      <label className="field" htmlFor={`${id}-shape`}>
        <span>Chamber shape</span>
        <select
          id={`${id}-shape`}
          value={draft.shape}
          onChange={(e) => updateDraft({ shape: e.target.value as V2BuilderDraft["shape"] })}
        >
          {SHAPES.map((shape) => (
            <option key={shape} value={shape}>
              {shape}
            </option>
          ))}
        </select>
      </label>

      {isRound ? (
        <>
          <label className="field" htmlFor={`${id}-diameter`}>
            <span>Diameter (m)</span>
            <input
              id={`${id}-diameter`}
              type="number"
              min="0.1"
              step="0.05"
              value={draft.diameter_m ?? ""}
              onChange={(e) => updateDraft({ diameter_m: parseOptionalNumber(e.target.value) })}
            />
          </label>
          {draft.shape === "polygon" && (
            <label className="field" htmlFor={`${id}-sides`}>
              <span>Polygon sides</span>
              <input
                id={`${id}-sides`}
                type="number"
                min="3"
                step="1"
                value={draft.sides ?? ""}
                onChange={(e) => updateDraft({ sides: parsePositiveInt(e.target.value) })}
              />
            </label>
          )}
        </>
      ) : (
        <>
          <label className="field" htmlFor={`${id}-length`}>
            <span>Interior length (m)</span>
            <input
              id={`${id}-length`}
              type="number"
              min="0.1"
              step="0.05"
              value={draft.length_m ?? ""}
              onChange={(e) => updateDraft({ length_m: parseOptionalNumber(e.target.value) })}
            />
          </label>
          <label className="field" htmlFor={`${id}-width`}>
            <span>Interior width (m)</span>
            <input
              id={`${id}-width`}
              type="number"
              min="0.1"
              step="0.05"
              value={draft.width_m ?? ""}
              onChange={(e) => updateDraft({ width_m: parseOptionalNumber(e.target.value) })}
            />
          </label>
        </>
      )}

      <label className="field" htmlFor={`${id}-height`}>
        <span>Wall / springing height (m)</span>
        <input
          id={`${id}-height`}
          type="number"
          min="0"
          step="0.05"
          value={draft.height_m ?? ""}
          onChange={(e) => updateDraft({ height_m: parseOptionalNumber(e.target.value) })}
        />
      </label>

      <label className="field" htmlFor={`${id}-roof-form`}>
        <span>Roof form</span>
        <select
          id={`${id}-roof-form`}
          value={draft.roof_form}
          onChange={(e) => updateDraft({ roof_form: e.target.value as V2BuilderDraft["roof_form"] })}
        >
          {ROOF_FORMS.map((form) => (
            <option key={form} value={form}>
              {form}
            </option>
          ))}
        </select>
      </label>

      {draft.roof_form !== "open" && draft.roof_form !== "flat" && (
        <>
          <label className="field" htmlFor={`${id}-roof-profile`}>
            <span>Roof profile</span>
            <select
              id={`${id}-roof-profile`}
              value={draft.roof_profile ?? ""}
              onChange={(e) => updateDraft({ roof_profile: e.target.value || null })}
            >
              <option value="">auto</option>
              {ROOF_PROFILES.map((profile) => (
                <option key={profile} value={profile}>
                  {profile}
                </option>
              ))}
            </select>
          </label>
          {draft.roof_form === "vault" && (
            <label className="field" htmlFor={`${id}-roof-spans`}>
              <span>Roof spans</span>
              <select
                id={`${id}-roof-spans`}
                value={draft.roof_spans ?? "across"}
                onChange={(e) =>
                  updateDraft({ roof_spans: e.target.value as V2BuilderDraft["roof_spans"] })
                }
              >
                <option value="across">across</option>
                <option value="along">along</option>
              </select>
            </label>
          )}
          <label className="field" htmlFor={`${id}-arch-rise`}>
            <span>Arch / dome rise (m)</span>
            <input
              id={`${id}-arch-rise`}
              type="number"
              min="0.01"
              step="0.02"
              value={draft.arch_rise_m ?? ""}
              onChange={(e) => updateDraft({ arch_rise_m: parseOptionalNumber(e.target.value) })}
            />
          </label>
        </>
      )}

      <label className="field" htmlFor={`${id}-crown-height`}>
        <span>Crown height (m)</span>
        <input
          id={`${id}-crown-height`}
          type="number"
          min="0.1"
          step="0.05"
          value={draft.crown_height_m ?? ""}
          onChange={(e) => updateDraft({ crown_height_m: parseOptionalNumber(e.target.value) })}
        />
      </label>

      <label className="check" htmlFor={`${id}-car-kiln`}>
        <input
          id={`${id}-car-kiln`}
          type="checkbox"
          checked={draft.is_car_kiln}
          onChange={(e) => updateDraft({ is_car_kiln: e.target.checked })}
        />
        Car / shuttle kiln
      </label>
    </div>
  );
}

/** Shared heating, fuel, burner, and electric element controls. */
export function HeatingFields({
  draft,
  updateDraft,
}: {
  draft: V2BuilderDraft;
  updateDraft: (patch: Partial<V2BuilderDraft>) => void;
}) {
  const id = useId();
  const hasFuel = draft.heating_kind !== "electric" && draft.heating_kind !== "none";
  const hasGasBurners = draft.heating_kind === "gas" || draft.heating_kind === "hybrid";
  const hasElements = draft.heating_kind === "electric" || draft.heating_kind === "hybrid";
  const faces = draft.element_faces ?? [];

  const toggleFace = (face: string) => {
    const next = faces.includes(face) ? faces.filter((f) => f !== face) : [...faces, face];
    updateDraft({ element_faces: next });
  };

  return (
    <div className="builder-grid">
      <label className="field" htmlFor={`${id}-heating`}>
        <span>Heating kind</span>
        <select
          id={`${id}-heating`}
          value={draft.heating_kind}
          onChange={(e) =>
            updateDraft({ heating_kind: e.target.value as V2BuilderDraft["heating_kind"] })
          }
        >
          {HEATING_KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {kind}
            </option>
          ))}
        </select>
      </label>

      {hasFuel && (
        <label className="field" htmlFor={`${id}-fuel`}>
          <span>Fuel</span>
          <select
            id={`${id}-fuel`}
            value={draft.fuel_kind ?? ""}
            onChange={(e) => updateDraft({ fuel_kind: e.target.value || null })}
          >
            <option value="">auto</option>
            {FUEL_KINDS.map((fuel) => (
              <option key={fuel} value={fuel}>
                {fuel}
              </option>
            ))}
          </select>
        </label>
      )}

      {hasGasBurners && (
        <>
          <label className="field" htmlFor={`${id}-burner-type`}>
            <span>Burner type</span>
            <select
              id={`${id}-burner-type`}
              value={draft.burner_type ?? "venturi"}
              onChange={(e) => updateDraft({ burner_type: e.target.value || null })}
            >
              {BURNER_TYPES.map((bt) => (
                <option key={bt} value={bt}>
                  {bt}
                </option>
              ))}
            </select>
          </label>
          <label className="field" htmlFor={`${id}-burner-model`}>
            <span>Burner model</span>
            <input
              id={`${id}-burner-model`}
              type="text"
              placeholder="e.g. venturi-34"
              value={draft.burner_model ?? ""}
              onChange={(e) => updateDraft({ burner_model: e.target.value || null })}
            />
          </label>
          <label className="field" htmlFor={`${id}-burner-count`}>
            <span>Burner count</span>
            <input
              id={`${id}-burner-count`}
              type="number"
              min="1"
              step="1"
              value={draft.burner_count ?? ""}
              onChange={(e) => updateDraft({ burner_count: parsePositiveInt(e.target.value) })}
            />
          </label>
          <label className="field" htmlFor={`${id}-burner-rating`}>
            <span>Burner rating (W)</span>
            <input
              id={`${id}-burner-rating`}
              type="number"
              min="100"
              step="500"
              value={draft.burner_rating_w ?? ""}
              onChange={(e) =>
                updateDraft({ burner_rating_w: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          <label className="field" htmlFor={`${id}-burner-pressure`}>
            <span>Manifold pressure (Pa)</span>
            <input
              id={`${id}-burner-pressure`}
              type="number"
              min="100"
              step="500"
              value={draft.burner_pressure_pa ?? ""}
              onChange={(e) =>
                updateDraft({ burner_pressure_pa: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
        </>
      )}

      {hasElements && (
        <>
          <label className="field" htmlFor={`${id}-el-alloy`}>
            <span>Element alloy</span>
            <input
              id={`${id}-el-alloy`}
              type="text"
              placeholder="kanthal-a1"
              value={draft.element_alloy ?? ""}
              onChange={(e) => updateDraft({ element_alloy: e.target.value || null })}
            />
          </label>
          <label className="field" htmlFor={`${id}-el-power`}>
            <span>Element power (W)</span>
            <input
              id={`${id}-el-power`}
              type="number"
              min="100"
              step="100"
              value={draft.element_power_w ?? ""}
              onChange={(e) =>
                updateDraft({ element_power_w: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          <label className="field" htmlFor={`${id}-el-voltage`}>
            <span>Supply voltage (V)</span>
            <input
              id={`${id}-el-voltage`}
              type="number"
              min="100"
              step="1"
              value={draft.element_voltage_v ?? ""}
              onChange={(e) =>
                updateDraft({ element_voltage_v: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          <label className="field" htmlFor={`${id}-el-current`}>
            <span>Supply current (A)</span>
            <input
              id={`${id}-el-current`}
              type="number"
              min="1"
              step="0.5"
              value={draft.element_current_a ?? ""}
              onChange={(e) =>
                updateDraft({ element_current_a: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          <label className="field" htmlFor={`${id}-el-breaker`}>
            <span>Breaker rating (A)</span>
            <input
              id={`${id}-el-breaker`}
              type="number"
              min="10"
              step="5"
              value={draft.element_breaker_a ?? ""}
              onChange={(e) =>
                updateDraft({ element_breaker_a: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          <label className="field" htmlFor={`${id}-el-count`}>
            <span>Element count</span>
            <input
              id={`${id}-el-count`}
              type="number"
              min="1"
              step="1"
              value={draft.element_count ?? ""}
              onChange={(e) => updateDraft({ element_count: parsePositiveInt(e.target.value) })}
            />
          </label>
          <div className="checks" role="group" aria-label="Element wall faces">
            {ELEMENT_FACES.map((face) => (
              <label key={face} className="check">
                <input
                  type="checkbox"
                  checked={faces.includes(face)}
                  onChange={() => toggleFace(face)}
                />
                {face}
              </label>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

/** Guided structured visual form editor for `schema: 2` kilns backed by `/api/v2/builder/*`. */
export function KilnFormEditor({
  source,
  onApplyYaml,
}: {
  source: string;
  onApplyYaml: (renderedSource: string) => void;
}) {
  const id = useId();
  const [draft, setDraft] = useState<V2BuilderDraft | null>(null);
  const [extracting, setExtracting] = useState(true);
  const [extractError, setExtractError] = useState<unknown>(null);
  const [applying, setApplying] = useState(false);
  const [applyError, setApplyError] = useState<unknown>(null);
  const [dirty, setDirty] = useState(false);
  const [reloadNonce, setReloadNonce] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setExtracting(true);
    setExtractError(null);
    void extractV2BuilderDraft({ source })
      .then((loaded) => {
        if (cancelled) return;
        setDraft(loaded);
        setDirty(false);
        setApplyError(null);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setDraft(null);
        setExtractError(err);
      })
      .finally(() => {
        if (!cancelled) setExtracting(false);
      });
    return () => {
      cancelled = true;
    };
  }, [source, reloadNonce]);

  const updateDraft = (patch: Partial<V2BuilderDraft>) => {
    setDraft((prev) => (prev ? { ...prev, ...patch } : prev));
    setDirty(true);
    setApplyError(null);
  };

  const handleApply = async () => {
    if (!draft) return;
    setApplying(true);
    setApplyError(null);
    try {
      const rendered = await renderV2BuilderYaml(draft);
      setDirty(false);
      onApplyYaml(rendered.source);
    } catch (err: unknown) {
      setApplyError(err);
    } finally {
      setApplying(false);
    }
  };

  if (extracting) {
    return (
      <div className="builder-section" aria-live="polite">
        <p className="muted">Loading visual form from YAML…</p>
      </div>
    );
  }

  if (extractError || !draft) {
    return (
      <div className="builder-section">
        <p className="muted">Could not parse this YAML into the visual form editor.</p>
        <ErrorAlert error={extractError ?? "Unable to extract builder draft."} />
        <div>
          <button
            type="button"
            className="secondary"
            onClick={() => setReloadNonce((n) => n + 1)}
          >
            Retry extract
          </button>
        </div>
      </div>
    );
  }

  return (
    <form
      className="builder-form"
      onSubmit={(e) => {
        e.preventDefault();
        void handleApply();
      }}
    >
      <div className="toolbar">
        <button type="button" disabled={applying} onClick={() => void handleApply()}>
          {applying ? "Applying…" : "Apply to YAML"}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={applying}
          onClick={() => setReloadNonce((n) => n + 1)}
        >
          Reload from YAML
        </button>
        {dirty && <span className="muted">Unapplied form edits</span>}
      </div>

      <ErrorAlert error={applyError} />

      <fieldset className="builder-section">
        <legend>Identity &amp; Preset</legend>
        <div className="builder-grid">
          <label className="field" htmlFor={`${id}-name`}>
            <span>Kiln name</span>
            <input
              id={`${id}-name`}
              type="text"
              value={draft.name}
              onChange={(e) => updateDraft({ name: e.target.value })}
            />
          </label>
          <label className="field" htmlFor={`${id}-id`}>
            <span>Kiln ID</span>
            <input
              id={`${id}-id`}
              type="text"
              value={draft.id}
              onChange={(e) => updateDraft({ id: e.target.value })}
            />
          </label>
          <label className="field" htmlFor={`${id}-preset`}>
            <span>Preset</span>
            <select
              id={`${id}-preset`}
              value={draft.preset}
              onChange={(e) => updateDraft({ preset: e.target.value })}
            >
              {KILN_PRESETS.map((preset) => (
                <option key={preset.id} value={preset.id}>
                  {preset.label} ({preset.id})
                </option>
              ))}
            </select>
          </label>
          <label className="field" htmlFor={`${id}-mode`}>
            <span>Mode</span>
            <select
              id={`${id}-mode`}
              value={draft.mode}
              onChange={(e) => updateDraft({ mode: e.target.value as V2BuilderDraft["mode"] })}
            >
              <option value="user">user</option>
              <option value="reference">reference</option>
            </select>
          </label>
          <label className="field" htmlFor={`${id}-units`}>
            <span>YAML output units</span>
            <select
              id={`${id}-units`}
              value={draft.units}
              onChange={(e) => updateDraft({ units: e.target.value as V2BuilderDraft["units"] })}
            >
              <option value="metric">metric</option>
              <option value="us">us</option>
            </select>
          </label>
          <label className="field" htmlFor={`${id}-follows`}>
            <span>Follows</span>
            <input
              id={`${id}-follows`}
              type="text"
              value={draft.follows ?? ""}
              onChange={(e) => updateDraft({ follows: e.target.value || null })}
            />
          </label>
          <label className="field" htmlFor={`${id}-notes`}>
            <span>Notes</span>
            <input
              id={`${id}-notes`}
              type="text"
              value={draft.notes}
              onChange={(e) => updateDraft({ notes: e.target.value })}
            />
          </label>
        </div>
      </fieldset>

      <fieldset className="builder-section">
        <legend>Chamber Shape &amp; Dimensions</legend>
        <ChamberDimensionFields draft={draft} updateDraft={updateDraft} />
      </fieldset>

      <fieldset className="builder-section">
        <legend>Lining Layers</legend>
        <LayerListEditor
          title="Wall layers"
          layers={draft.wall_layers ?? []}
          onChange={(wall_layers) => updateDraft({ wall_layers })}
        />
        <LayerListEditor
          title="Crown layers"
          layers={draft.crown_layers ?? []}
          onChange={(crown_layers) => updateDraft({ crown_layers })}
        />
        <LayerListEditor
          title="Floor layers"
          layers={draft.floor_layers ?? []}
          onChange={(floor_layers) => updateDraft({ floor_layers })}
        />
      </fieldset>

      <fieldset className="builder-section">
        <legend>Heating, Fuel, Elements &amp; Burners</legend>
        <HeatingFields draft={draft} updateDraft={updateDraft} />
      </fieldset>

      <fieldset className="builder-section">
        <legend>Chimney, Flue, Draft &amp; Target Firing</legend>
        <div className="builder-grid">
          <label className="field" htmlFor={`${id}-draft-kind`}>
            <span>Draft</span>
            <select
              id={`${id}-draft-kind`}
              value={draft.draft_kind}
              onChange={(e) => updateDraft({ draft_kind: e.target.value })}
            >
              {DRAFT_KINDS.map((dk) => (
                <option key={dk} value={dk}>
                  {dk}
                </option>
              ))}
            </select>
          </label>
          <label className="field" htmlFor={`${id}-atmosphere`}>
            <span>Atmosphere</span>
            <select
              id={`${id}-atmosphere`}
              value={draft.atmosphere ?? ""}
              onChange={(e) => updateDraft({ atmosphere: e.target.value || null })}
            >
              <option value="">unspecified</option>
              {ATMOSPHERES.map((atm) => (
                <option key={atm} value={atm}>
                  {atm}
                </option>
              ))}
            </select>
          </label>
          <label className="field" htmlFor={`${id}-target-cone`}>
            <span>Target cone</span>
            <input
              id={`${id}-target-cone`}
              type="text"
              value={draft.target_cone ?? ""}
              onChange={(e) => updateDraft({ target_cone: e.target.value || null })}
            />
          </label>
          <label className="field" htmlFor={`${id}-target-temp`}>
            <span>Target temp (°C)</span>
            <input
              id={`${id}-target-temp`}
              type="number"
              min="100"
              step="10"
              value={draft.target_temp_c ?? ""}
              onChange={(e) =>
                updateDraft({ target_temp_c: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          <label className="field" htmlFor={`${id}-target-rate`}>
            <span>Target rate (°C/hr)</span>
            <input
              id={`${id}-target-rate`}
              type="number"
              min="10"
              step="5"
              value={draft.target_rate_c_per_hr}
              onChange={(e) => {
                const n = Number(e.target.value);
                if (Number.isFinite(n) && n > 0) {
                  updateDraft({ target_rate_c_per_hr: Math.round(n) });
                }
              }}
            />
          </label>
          <label className="field" htmlFor={`${id}-firing-time`}>
            <span>Firing time (hr)</span>
            <input
              id={`${id}-firing-time`}
              type="number"
              min="0.5"
              step="0.5"
              value={draft.firing_time_hr ?? ""}
              onChange={(e) =>
                updateDraft({ firing_time_hr: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          <label className="field" htmlFor={`${id}-chimney-shape`}>
            <span>Chimney shape</span>
            <select
              id={`${id}-chimney-shape`}
              value={draft.chimney_shape ?? ""}
              onChange={(e) =>
                updateDraft({
                  chimney_shape: (e.target.value || null) as V2BuilderDraft["chimney_shape"],
                })
              }
            >
              <option value="">none / auto</option>
              <option value="rectangle">rectangle</option>
              <option value="circle">circle</option>
            </select>
          </label>
          <label className="field" htmlFor={`${id}-chimney-height`}>
            <span>Chimney height (m)</span>
            <input
              id={`${id}-chimney-height`}
              type="number"
              min="0"
              step="0.1"
              value={draft.chimney_height_m ?? ""}
              onChange={(e) =>
                updateDraft({ chimney_height_m: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          {draft.chimney_shape === "circle" ? (
            <label className="field" htmlFor={`${id}-chimney-diam`}>
              <span>Chimney diameter (m)</span>
              <input
                id={`${id}-chimney-diam`}
                type="number"
                min="0"
                step="0.02"
                value={draft.chimney_diameter_m ?? ""}
                onChange={(e) =>
                  updateDraft({ chimney_diameter_m: parseOptionalNumber(e.target.value) })
                }
              />
            </label>
          ) : (
            <>
              <label className="field" htmlFor={`${id}-chimney-width`}>
                <span>Chimney width (m)</span>
                <input
                  id={`${id}-chimney-width`}
                  type="number"
                  min="0"
                  step="0.02"
                  value={draft.chimney_width_m ?? ""}
                  onChange={(e) =>
                    updateDraft({ chimney_width_m: parseOptionalNumber(e.target.value) })
                  }
                />
              </label>
              <label className="field" htmlFor={`${id}-chimney-depth`}>
                <span>Chimney depth (m)</span>
                <input
                  id={`${id}-chimney-depth`}
                  type="number"
                  min="0"
                  step="0.02"
                  value={draft.chimney_depth_m ?? ""}
                  onChange={(e) =>
                    updateDraft({ chimney_depth_m: parseOptionalNumber(e.target.value) })
                  }
                />
              </label>
            </>
          )}
          <label className="field" htmlFor={`${id}-flue-width`}>
            <span>Flue width (m)</span>
            <input
              id={`${id}-flue-width`}
              type="number"
              min="0"
              step="0.02"
              value={draft.flue_width_m ?? ""}
              onChange={(e) =>
                updateDraft({ flue_width_m: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          <label className="field" htmlFor={`${id}-flue-height`}>
            <span>Flue height (m)</span>
            <input
              id={`${id}-flue-height`}
              type="number"
              min="0"
              step="0.02"
              value={draft.flue_height_m ?? ""}
              onChange={(e) =>
                updateDraft({ flue_height_m: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
          <label className="field" htmlFor={`${id}-flue-area`}>
            <span>Flue area (m²)</span>
            <input
              id={`${id}-flue-area`}
              type="number"
              min="0"
              step="0.005"
              value={draft.flue_area_m2 ?? ""}
              onChange={(e) =>
                updateDraft({ flue_area_m2: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
        </div>
      </fieldset>

      <fieldset className="builder-section">
        <legend>Restraint &amp; Site</legend>
        <div className="builder-grid">
          <label className="field" htmlFor={`${id}-restraint`}>
            <span>Restraint</span>
            <select
              id={`${id}-restraint`}
              value={draft.restraint_by ?? ""}
              onChange={(e) => updateDraft({ restraint_by: e.target.value || null })}
            >
              <option value="">unspecified</option>
              {RESTRAINTS.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </label>
          <label className="field" htmlFor={`${id}-shell-finish`}>
            <span>Shell finish</span>
            <select
              id={`${id}-shell-finish`}
              value={draft.shell_finish ?? ""}
              onChange={(e) => updateDraft({ shell_finish: e.target.value || null })}
            >
              <option value="">unspecified</option>
              {SHELL_FINISHES.map((finish) => (
                <option key={finish} value={finish}>
                  {finish}
                </option>
              ))}
            </select>
          </label>
          <label className="field" htmlFor={`${id}-ambient`}>
            <span>Ambient temp (°C)</span>
            <input
              id={`${id}-ambient`}
              type="number"
              step="1"
              value={draft.ambient_temp_c ?? ""}
              onChange={(e) =>
                updateDraft({ ambient_temp_c: parseOptionalNumber(e.target.value) })
              }
            />
          </label>
            <label className="field" htmlFor={`${id}-elevation`}>
              <span>Elevation (m)</span>
              <input
                id={`${id}-elevation`}
                type="number"
                step="10"
                value={draft.elevation_m ?? ""}
                onChange={(e) =>
                  updateDraft({ elevation_m: parseOptionalNumber(e.target.value) })
                }
              />
            </label>
          </div>
        </fieldset>

        {draft.shape !== "circle" && draft.shape !== "polygon" && (
          <fieldset className="builder-section">
            <legend>Door, Bag Wall &amp; Firebox</legend>
            <div className="builder-grid">
              <label className="field" htmlFor={`${id}-door-width`}>
                <span>Door width (m)</span>
                <input
                  id={`${id}-door-width`}
                  type="number"
                  min="0"
                  step="0.05"
                  value={draft.door_width_m ?? ""}
                  onChange={(e) =>
                    updateDraft({ door_width_m: parseOptionalNumber(e.target.value) })
                  }
                />
              </label>
              <label className="field" htmlFor={`${id}-door-height`}>
                <span>Door height (m)</span>
                <input
                  id={`${id}-door-height`}
                  type="number"
                  min="0"
                  step="0.05"
                  value={draft.door_height_m ?? ""}
                  onChange={(e) =>
                    updateDraft({ door_height_m: parseOptionalNumber(e.target.value) })
                  }
                />
              </label>
              <label className="field" htmlFor={`${id}-bagwall-height`}>
                <span>Bag wall height (m)</span>
                <input
                  id={`${id}-bagwall-height`}
                  type="number"
                  min="0"
                  step="0.05"
                  value={draft.bag_wall_height_m ?? ""}
                  onChange={(e) =>
                    updateDraft({ bag_wall_height_m: parseOptionalNumber(e.target.value) })
                  }
                />
              </label>
              <label className="field" htmlFor={`${id}-bagwall-thickness`}>
                <span>Bag wall thickness (m)</span>
                <input
                  id={`${id}-bagwall-thickness`}
                  type="number"
                  min="0"
                  step="0.01"
                  value={draft.bag_wall_thickness_m ?? ""}
                  onChange={(e) =>
                    updateDraft({ bag_wall_thickness_m: parseOptionalNumber(e.target.value) })
                  }
                />
              </label>
              {(draft.heating_kind === "wood" ||
                draft.heating_kind === "solid" ||
                draft.heating_kind === "oil") && (
                <>
                  <label className="field" htmlFor={`${id}-firebox-width`}>
                    <span>Firebox width (m)</span>
                    <input
                      id={`${id}-firebox-width`}
                      type="number"
                      min="0"
                      step="0.05"
                      value={draft.firebox_width_m ?? ""}
                      onChange={(e) =>
                        updateDraft({ firebox_width_m: parseOptionalNumber(e.target.value) })
                      }
                    />
                  </label>
                  <label className="field" htmlFor={`${id}-firebox-length`}>
                    <span>Firebox length (m)</span>
                    <input
                      id={`${id}-firebox-length`}
                      type="number"
                      min="0"
                      step="0.05"
                      value={draft.firebox_length_m ?? ""}
                      onChange={(e) =>
                        updateDraft({ firebox_length_m: parseOptionalNumber(e.target.value) })
                      }
                    />
                  </label>
                </>
              )}
            </div>
          </fieldset>
        )}
    </form>
  );
}
