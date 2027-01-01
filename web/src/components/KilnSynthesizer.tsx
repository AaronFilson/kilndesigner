// Parametric kiln synthesizer ("Design from Spec") backed by the 52-kiln reference catalog.
import { useState, type FormEvent } from "react";

import {
  useV2Synthesize,
  useV2SynthesizeResolved,
  type V2Report,
  type V2SynthesizeRequest,
  type V2SynthesizeResolvedResponse,
  type V2SynthesizeResponse,
} from "../api";
import {
  coneLabel,
  formatValue,
  ft3ToLiters,
  lengthToM,
  litersToFt3,
  mToLength,
  useDesignerUnits,
} from "../units";
import { KilnViewer3D } from "./KilnViewer3D";
import { ErrorAlert } from "./Problems";
import { LengthUnitSwitcher, UnitNumberInput } from "./UnitNumberInput";
import { V2ReportView } from "./V2ReportView";

export type SynthesizerSeed = Partial<V2SynthesizeRequest>;

const FUELS: [V2SynthesizeRequest["fuel_kind"], string][] = [
  ["propane", "Propane (gas)"],
  ["natural_gas", "Natural gas"],
  ["electric", "Electric elements"],
  ["wood", "Wood"],
  ["oil", "Fuel oil"],
  ["hybrid_electric_gas", "Hybrid electric + gas"],
];

const DRAFTS: [V2SynthesizeRequest["draft_kind"], string][] = [
  ["downdraft", "Downdraft"],
  ["crossdraft", "Cross-draft"],
  ["updraft", "Updraft"],
  ["catenary", "Catenary arch"],
  ["none", "None (electric)"],
];

const ATMOSPHERES: [V2SynthesizeRequest["atmosphere"], string][] = [
  ["reduction", "Reduction"],
  ["oxidation", "Oxidation"],
  ["salt_soda", "Salt / soda vapor"],
];

const ROOFS: [V2SynthesizeRequest["roof_preference"], string][] = [
  ["auto", "Automatic from brief"],
  ["vault", "Sprung arch / barrel vault"],
  ["catenary", "Self-supporting catenary"],
  ["dome", "Castable or brick dome"],
  ["flat", "Flat slab / lid"],
];

/** Form-driven kiln synthesizer producing schema-2 YAML, precedents, and validated V2Report. */
export function KilnSynthesizer({
  seed,
  onComplete,
}: {
  seed?: SynthesizerSeed | null;
  onComplete: (yamlSource: string, generatedName: string) => void;
}) {
  const synthesize = useV2Synthesize();
  const synthesizeResolved = useV2SynthesizeResolved();
  const { units, lengthUnit, setLengthUnit } = useDesignerUnits();
  const isImp = units === "imperial";

  const [name, setName] = useState(seed?.name ?? "Synthesized Studio Kiln");
  const [wareVolumeL, setWareVolumeL] = useState(seed?.ware_volume_l ?? 350);
  const [targetCone, setTargetCone] = useState(seed?.target_cone ?? "10");
  const [fuelKind, setFuelKind] = useState<NonNullable<V2SynthesizeRequest["fuel_kind"]>>(
    seed?.fuel_kind ?? "propane",
  );
  const [draftKind, setDraftKind] = useState<NonNullable<V2SynthesizeRequest["draft_kind"]>>(
    seed?.draft_kind ?? "downdraft",
  );
  const [atmosphere, setAtmosphere] = useState<NonNullable<V2SynthesizeRequest["atmosphere"]>>(
    seed?.atmosphere ?? "reduction",
  );
  const [roofPreference, setRoofPreference] = useState<
    NonNullable<V2SynthesizeRequest["roof_preference"]>
  >(seed?.roof_preference ?? "auto");
  const [maxOuterWidthM, setMaxOuterWidthM] = useState<number | null>(
    seed?.max_outer_width_m ?? null,
  );
  const [targetFiringHours, setTargetFiringHours] = useState(
    seed?.target_firing_hours != null ? String(seed.target_firing_hours) : "",
  );
  const [runFiring, setRunFiring] = useState(seed?.run_firing ?? true);
  const [result, setResult] = useState<V2SynthesizeResponse | null>(null);
  const [resolvedResult, setResolvedResult] = useState<V2SynthesizeResolvedResponse | null>(null);

  const buildBrief = (): V2SynthesizeRequest => {
    const hoursNum = targetFiringHours.trim() ? Number(targetFiringHours) : null;
    return {
      name: name.trim() || "Synthesized Kiln",
      ware_volume_l: Math.max(10, wareVolumeL),
      target_cone: targetCone.trim() || "10",
      fuel_kind: fuelKind,
      draft_kind: draftKind,
      atmosphere,
      roof_preference: roofPreference,
      max_outer_width_m:
        maxOuterWidthM !== null && Number.isFinite(maxOuterWidthM) && maxOuterWidthM > 0
          ? maxOuterWidthM
          : null,
      target_firing_hours: hoursNum !== null && Number.isFinite(hoursNum) && hoursNum > 0 ? hoursNum : null,
      run_firing: runFiring,
    };
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    synthesize.mutate(buildBrief(), {
      onSuccess: (res) => {
        setResult(res);
      },
    });
  };

  const onBuildResolved = () => {
    synthesizeResolved.mutate(buildBrief(), {
      onSuccess: (res) => {
        setResolvedResult(res);
      },
    });
  };

  const downloadResolvedYaml = () => {
    if (!resolvedResult) return;
    const blob = new Blob([resolvedResult.yaml_text], { type: "text/yaml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    const slug =
      resolvedResult.name
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "") || "synthesized";
    link.download = `${slug}-schema3.yaml`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="synthesizer">
      <form className="synthesizer-form" onSubmit={onSubmit}>
        <div className="toolbar" style={{ marginBottom: "0.75rem" }}>
          <span className="muted">Units</span>
          <LengthUnitSwitcher value={lengthUnit} onChange={setLengthUnit} />
        </div>
        <div className="form-grid">
          <label className="field">
            <span>Design name</span>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Studio Kiln"
            />
          </label>
          <label className="field">
            <span>{isImp ? "Ware stack volume (ft³)" : "Ware stack volume (L)"}</span>
            <UnitNumberInput
              ariaLabel={isImp ? "Ware stack volume (ft³)" : "Ware stack volume (L)"}
              valueSI={wareVolumeL}
              onChangeSI={(next) => {
                if (next !== null && Number.isFinite(next)) setWareVolumeL(next);
              }}
              toDisplay={(l) => (isImp ? litersToFt3(l) : l)}
              fromDisplay={(v) => (isImp ? ft3ToLiters(v) : v)}
              min={isImp ? "0.7" : "20"}
              step={isImp ? "0.5" : "10"}
              precision={isImp ? 2 : 1}
              allowNull={false}
            />
          </label>
          <label className="field">
            <span>Target cone</span>
            <input
              type="text"
              value={targetCone}
              onChange={(e) => setTargetCone(e.target.value)}
              placeholder="10"
            />
          </label>
          <label className="field">
            <span>Fuel / heat source</span>
            <select
              value={fuelKind}
              onChange={(e) =>
                setFuelKind(e.target.value as NonNullable<V2SynthesizeRequest["fuel_kind"]>)
              }
            >
              {FUELS.map(([k, lbl]) => (
                <option key={k} value={k}>
                  {lbl}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Draft</span>
            <select
              value={draftKind}
              onChange={(e) =>
                setDraftKind(e.target.value as NonNullable<V2SynthesizeRequest["draft_kind"]>)
              }
            >
              {DRAFTS.map(([k, lbl]) => (
                <option key={k} value={k}>
                  {lbl}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Atmosphere</span>
            <select
              value={atmosphere}
              onChange={(e) =>
                setAtmosphere(e.target.value as NonNullable<V2SynthesizeRequest["atmosphere"]>)
              }
            >
              {ATMOSPHERES.map(([k, lbl]) => (
                <option key={k} value={k}>
                  {lbl}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Roof form</span>
            <select
              value={roofPreference}
              onChange={(e) =>
                setRoofPreference(
                  e.target.value as NonNullable<V2SynthesizeRequest["roof_preference"]>,
                )
              }
            >
              {ROOFS.map(([k, lbl]) => (
                <option key={k} value={k}>
                  {lbl}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>{`Max outer width (${lengthUnit}, optional)`}</span>
            <UnitNumberInput
              ariaLabel={`Max outer width (${lengthUnit}, optional)`}
              valueSI={maxOuterWidthM}
              onChangeSI={(next) => setMaxOuterWidthM(next)}
              toDisplay={(m) => mToLength(m, lengthUnit)}
              fromDisplay={(v) => lengthToM(v, lengthUnit)}
              min={lengthUnit === "in" ? "16" : lengthUnit === "ft" ? "1.3" : "0.4"}
              step={lengthUnit === "in" ? "1" : "0.05"}
              precision={lengthUnit === "in" ? 1 : 2}
              placeholder="No cap"
            />
          </label>
          <label className="field">
            <span>Target firing hours (optional)</span>
            <input
              type="number"
              min={1}
              step={0.5}
              value={targetFiringHours}
              onChange={(e) => setTargetFiringHours(e.target.value)}
              placeholder="Auto"
            />
          </label>
        </div>
        <div className="toolbar" style={{ marginTop: "0.75rem" }}>
          <label className="v2-toggle">
            <input
              type="checkbox"
              checked={runFiring}
              onChange={(e) => setRunFiring(e.target.checked)}
            />{" "}
            Validate cold-to-cone firing &amp; ΔCone uniformity
          </label>
          <button type="submit" disabled={synthesize.isPending}>
            {synthesize.isPending ? "Synthesizing…" : "Synthesize Kiln"}
          </button>
          <button
            type="button"
            className="secondary"
            disabled={synthesizeResolved.isPending}
            onClick={onBuildResolved}
          >
            {synthesizeResolved.isPending
              ? "Building Brick CAD…"
              : "Build Brick-by-Brick CAD (schema: 3)"}
          </button>
        </div>
      </form>

      <ErrorAlert error={synthesize.error} />
      <ErrorAlert error={synthesizeResolved.error} />

      {resolvedResult && (
        <div className="synthesis-result" style={{ marginTop: "1rem" }}>
          <div className="toolbar">
            <div>
              <strong>{resolvedResult.name}</strong>{" "}
              <span className="pill">{resolvedResult.kind}</span>{" "}
              <span className="pill">{resolvedResult.part_count} parts</span>{" "}
              <span className="pill">
                {formatValue(resolvedResult.total_volume_m3, "m³", units)}
              </span>
            </div>
            <button type="button" onClick={downloadResolvedYaml}>
              Download schema: 3 YAML
            </button>
          </div>

          <section>
            <h3>Brick-by-Brick CAD (schema: 3)</h3>
            <KilnViewer3D resolvedMesh={resolvedResult.mesh} />
          </section>

          <section>
            <h3>Orthographic Architectural Sheet</h3>
            <img
              src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(resolvedResult.sheet_svg)}`}
              alt={`Orthographic sheet for ${resolvedResult.name}`}
              style={{ maxWidth: "100%", height: "auto", background: "#fff" }}
            />
          </section>

          <details>
            <summary>schema: 3 YAML source</summary>
            <pre>{resolvedResult.yaml_text}</pre>
          </details>

          <details>
            <summary>Engineering Report</summary>
            <pre>{resolvedResult.report_markdown}</pre>
          </details>
        </div>
      )}

      {result && (
        <div className="synthesis-result" style={{ marginTop: "1rem" }}>
          <div className="toolbar">
            <strong>
              {result.name} ({coneLabel(targetCone)})
            </strong>
            <button
              type="button"
              onClick={() => onComplete(result.yaml_text, result.name)}
            >
              Load into editor
            </button>
          </div>

          <section>
            <h3>Nearest Published Reference Precedents</h3>
            <ul className="design-list">
              {result.precedents.map((p) => (
                <li key={p.kiln_id}>
                  <div>
                    <strong>{p.name}</strong> (<code>{p.kiln_id}</code>) · Similarity{" "}
                    {(p.similarity_score * 100).toFixed(0)}%
                    <div className="catalog-meta">
                      {p.shared_traits.map((t) => (
                        <span key={t} className="pill">
                          {t}
                        </span>
                      ))}
                    </div>
                  </div>
                  <span className="muted">{p.citation}</span>
                </li>
              ))}
            </ul>
          </section>

          <section>
            <h3>Sizing &amp; Material Rationale</h3>
            <dl className="rows">
              {result.design_rationale.map((item) => (
                <div key={item.parameter}>
                  <dt>{item.parameter}</dt>
                  <dd>
                    <strong>{String(item.value ?? "")}</strong> — {item.reason}
                  </dd>
                </div>
              ))}
            </dl>
          </section>

          <V2ReportView report={result.report as unknown as V2Report} />
        </div>
      )}
    </div>
  );
}
