// 3-step guided kiln builder wizard ("Build from scratch") producing schema: 2 YAML.
import type { V2BuilderDraft } from "@kilndesigner/api-client";
import { useId, useState } from "react";

import { renderV2BuilderYaml } from "../api";
import { formatLengthInUnit, type LengthUnit, useDesignerUnits } from "../units";
import {
  ATMOSPHERES,
  ChamberDimensionFields,
  createDraftForPreset,
  DRAFT_KINDS,
  HeatingFields,
  KILN_PRESETS,
  LayerListEditor,
  RESTRAINTS,
} from "./KilnFormEditor";
import { ErrorAlert } from "./Problems";
import { LengthUnitSwitcher } from "./UnitNumberInput";

type WizardStep = 1 | 2 | 3;

const STEPS: readonly [WizardStep, string][] = [
  [1, "1. Choose Preset & Shape"],
  [2, "2. Dimensions & Lining"],
  [3, "3. Firing & Generate"],
];

function summarizeDimensions(draft: V2BuilderDraft, lengthUnit: LengthUnit): string {
  if (draft.shape === "circle" || draft.shape === "polygon") {
    const d =
      draft.diameter_m != null ? `Ø ${formatLengthInUnit(draft.diameter_m, lengthUnit)}` : "diameter unset";
    const h =
      draft.height_m != null ? ` × ${formatLengthInUnit(draft.height_m, lengthUnit)} high` : "";
    return `${d}${h}`;
  }
  const l = draft.length_m != null ? formatLengthInUnit(draft.length_m, lengthUnit) : "?";
  const w = draft.width_m != null ? formatLengthInUnit(draft.width_m, lengthUnit) : "?";
  const h = draft.height_m != null ? formatLengthInUnit(draft.height_m, lengthUnit) : "?";
  return `${l} × ${w} × ${h}`;
}

/** 3-step guided "Build from scratch" wizard generating schema: 2 YAML via `/api/v2/builder/render`. */
export function KilnWizard({ onComplete }: { onComplete: (source: string) => void }) {
  const id = useId();
  const { lengthUnit, setLengthUnit } = useDesignerUnits();
  const [step, setStep] = useState<WizardStep>(1);
  const [draft, setDraft] = useState<V2BuilderDraft>(() =>
    createDraftForPreset("sprung_arch", { name: "My Custom Kiln", id: "my-custom-kiln" }),
  );
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const updateDraft = (patch: Partial<V2BuilderDraft>) => {
    setDraft((prev) => ({ ...prev, ...patch }));
    setError(null);
  };

  const handleLengthUnitChange = (next: LengthUnit) => {
    setLengthUnit(next);
    updateDraft({ units: next === "m" ? "metric" : "us", length_unit: next });
  };

  const selectPreset = (presetId: string) => {
    setDraft((prev) =>
      createDraftForPreset(presetId, {
        name: prev.name,
        id: prev.id,
        notes: prev.notes,
      }),
    );
    setError(null);
  };

  const handleGenerate = async () => {
    setGenerating(true);
    setError(null);
    try {
      const rendered = await renderV2BuilderYaml(draft);
      onComplete(rendered.source);
    } catch (err: unknown) {
      setError(err);
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="wizard" aria-label="Build from scratch wizard">
      <div className="toolbar">
        <div className="wizard-steps" role="tablist" aria-label="Wizard steps">
          {STEPS.map(([num, label]) => (
            <button
              key={num}
              type="button"
              role="tab"
              aria-selected={step === num}
              className={`wizard-step${step === num ? " active" : ""}`}
              onClick={() => setStep(num)}
            >
              {label}
            </button>
          ))}
        </div>
        <LengthUnitSwitcher value={lengthUnit} onChange={handleLengthUnitChange} />
      </div>

      {step === 1 && (
        <section className="builder-section" aria-label="Choose Preset & Shape">
          <h3>Choose Preset &amp; Shape</h3>
          <div className="wizard-presets">
            {KILN_PRESETS.map((preset) => {
              const active = draft.preset === preset.id;
              return (
                <button
                  key={preset.id}
                  type="button"
                  className={active ? "card active" : "card"}
                  aria-pressed={active}
                  onClick={() => selectPreset(preset.id)}
                >
                  <strong>{preset.label}</strong>
                  <span>{preset.summary}</span>
                </button>
              );
            })}
          </div>

          <div className="builder-grid">
            <label className="field" htmlFor={`${id}-wiz-name`}>
              <span>Design name</span>
              <input
                id={`${id}-wiz-name`}
                type="text"
                value={draft.name}
                onChange={(e) => updateDraft({ name: e.target.value })}
              />
            </label>
            <label className="field" htmlFor={`${id}-wiz-notes`}>
              <span>Notes</span>
              <input
                id={`${id}-wiz-notes`}
                type="text"
                placeholder="Optional studio notes…"
                value={draft.notes}
                onChange={(e) => updateDraft({ notes: e.target.value })}
              />
            </label>
          </div>

          <div className="toolbar">
            <button type="button" onClick={() => setStep(2)}>
              Next: Dimensions &amp; Lining
            </button>
          </div>
        </section>
      )}

      {step === 2 && (
        <section className="builder-section" aria-label="Dimensions & Lining">
          <h3>Dimensions &amp; Lining</h3>
          <ChamberDimensionFields
            draft={draft}
            updateDraft={updateDraft}
            lengthUnit={lengthUnit}
          />

          <LayerListEditor
            title="Wall layers"
            layers={draft.wall_layers ?? []}
            onChange={(wall_layers) => updateDraft({ wall_layers })}
            lengthUnit={lengthUnit}
          />
          <LayerListEditor
            title="Crown layers"
            layers={draft.crown_layers ?? []}
            onChange={(crown_layers) => updateDraft({ crown_layers })}
            lengthUnit={lengthUnit}
          />
          <LayerListEditor
            title="Floor layers"
            layers={draft.floor_layers ?? []}
            onChange={(floor_layers) => updateDraft({ floor_layers })}
            lengthUnit={lengthUnit}
          />

          <div className="toolbar">
            <button type="button" className="secondary" onClick={() => setStep(1)}>
              Back
            </button>
            <button type="button" onClick={() => setStep(3)}>
              Next: Firing &amp; Generate
            </button>
          </div>
        </section>
      )}

      {step === 3 && (
        <section className="builder-section" aria-label="Firing & Generate">
          <h3>Firing &amp; Generate</h3>
          <HeatingFields draft={draft} updateDraft={updateDraft} lengthUnit={lengthUnit} />

          <div className="builder-grid">
            <label className="field" htmlFor={`${id}-wiz-cone`}>
              <span>Target cone</span>
              <input
                id={`${id}-wiz-cone`}
                type="text"
                value={draft.target_cone ?? ""}
                onChange={(e) => updateDraft({ target_cone: e.target.value || null })}
              />
            </label>
            <label className="field" htmlFor={`${id}-wiz-atm`}>
              <span>Atmosphere</span>
              <select
                id={`${id}-wiz-atm`}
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
            <label className="field" htmlFor={`${id}-wiz-draft`}>
              <span>Draft</span>
              <select
                id={`${id}-wiz-draft`}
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
            <label className="field" htmlFor={`${id}-wiz-restraint`}>
              <span>Restraint</span>
              <select
                id={`${id}-wiz-restraint`}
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
          </div>

          <div className="builder-section">
            <h3>Summary preview</h3>
            <dl className="rows">
              <div>
                <dt>Design</dt>
                <dd>{draft.name || "Untitled Kiln"}</dd>
              </div>
              <div>
                <dt>Preset</dt>
                <dd>{draft.preset}</dd>
              </div>
              <div>
                <dt>Shape &amp; dimensions</dt>
                <dd>
                  {draft.shape} · {summarizeDimensions(draft, lengthUnit)}
                </dd>
              </div>
              <div>
                <dt>Roof</dt>
                <dd>
                  {draft.roof_form}
                  {draft.roof_profile ? ` (${draft.roof_profile})` : ""}
                </dd>
              </div>
              <div>
                <dt>Lining layers</dt>
                <dd>
                  {(draft.wall_layers ?? []).length} wall · {(draft.crown_layers ?? []).length}{" "}
                  crown · {(draft.floor_layers ?? []).length} floor
                </dd>
              </div>
              <div>
                <dt>Heating &amp; target</dt>
                <dd>
                  {draft.heating_kind}
                  {draft.target_cone ? ` · cone ${draft.target_cone}` : ""}
                  {draft.atmosphere ? ` · ${draft.atmosphere}` : ""}
                </dd>
              </div>
            </dl>
          </div>

          <ErrorAlert error={error} />

          <div className="toolbar">
            <button type="button" className="secondary" disabled={generating} onClick={() => setStep(2)}>
              Back
            </button>
            <button type="button" disabled={generating} onClick={() => void handleGenerate()}>
              {generating ? "Generating…" : "Generate & Open in Editor"}
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
