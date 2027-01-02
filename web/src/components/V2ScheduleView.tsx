// Interactive ceramic firing schedule editor, curve plotter, furniture planner, and controller export.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  compareV2FiringLog,
  downloadTextFile,
  evaluateV2Schedule,
  useV2SchedulePresets,
  type V2SchedulePreset,
  type V2ScheduleResponse,
  type V2ScheduleSegmentInput,
} from "../api";
import { FiringLogCalibrationCard } from "./FiringLogCalibrationCard";
import {
  cRateToDisplay,
  cToTemp,
  displayRateToC,
  formatLengthM,
  formatNumber,
  formatValue,
  lengthToM,
  mToLength,
  tempToC,
  tempUnit,
  useDesignerUnits,
} from "../units";
import { LineChart, type Series } from "./LineChart";
import { ErrorAlert } from "./Problems";
import { UnitNumberInput } from "./UnitNumberInput";

function cloneSegments(segments: readonly V2ScheduleSegmentInput[]): V2ScheduleSegmentInput[] {
  return segments.map((seg) => ({
    label: seg.label,
    target_temp_c: seg.target_temp_c,
    rate_c_per_hr: seg.rate_c_per_hr ?? null,
    duration_hr: seg.duration_hr ?? null,
    hold_hr: seg.hold_hr ?? 0,
    segment_type: seg.segment_type ?? "ramp",
  }));
}

function slugifyName(name: string): string {
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
  return slug || "firing-schedule";
}

/** Firing schedule & kiln furniture planner backed by /api/v2/schedules/presets and /api/v2/schedule. */
export function V2ScheduleView({
  source,
  resolve = false,
}: {
  source?: string | null;
  resolve?: boolean;
}) {
  const { units, lengthUnit } = useDesignerUnits();
  const isImp = units === "imperial";
  const presets = useV2SchedulePresets();

  const [selectedPresetId, setSelectedPresetId] = useState<string>("");
  const [scheduleName, setScheduleName] = useState<string>("Custom Firing Schedule");
  const [segments, setSegments] = useState<V2ScheduleSegmentInput[]>([]);
  const [ambientC, setAmbientC] = useState<number>(20);
  const [shelfClearanceM, setShelfClearanceM] = useState<number>(0.2032);
  const [wareDensityKgM3, setWareDensityKgM3] = useState<number>(160);
  const [autoEvaluate, setAutoEvaluate] = useState<boolean>(true);

  const [evaluating, setEvaluating] = useState<boolean>(false);
  const [evalError, setEvalError] = useState<unknown>(null);
  const [result, setResult] = useState<V2ScheduleResponse | null>(null);
  const [copyStatus, setCopyStatus] = useState<string | null>(null);

  const requestSeqRef = useRef(0);

  useEffect(() => {
    const list = presets.data;
    if (!list || list.length === 0 || selectedPresetId) return;
    const first = list[0]!;
    setSelectedPresetId(first.id);
    setScheduleName(first.name);
    setSegments(cloneSegments(first.segments));
  }, [presets.data, selectedPresetId]);

  const trimmedSource = source?.trim() ?? "";

  const runEvaluation = useCallback(
    async (
      segs: V2ScheduleSegmentInput[],
      presetId: string,
      name: string,
      ambC: number,
      clearance: number,
      wareDensity: number,
      yamlSource: string,
      applyResolve: boolean,
    ) => {
      if (segs.length === 0 && !presetId) return;
      const seq = requestSeqRef.current + 1;
      requestSeqRef.current = seq;
      setEvaluating(true);
      setEvalError(null);
      try {
        const res = await evaluateV2Schedule({
          preset: presetId || null,
          name: name.trim() || null,
          ambient_c: ambC,
          segments: segs.length > 0 ? segs : null,
          source: yamlSource.length > 0 ? yamlSource : null,
          ...(applyResolve ? { resolve: true } : {}),
          shelf_clearance_m: clearance,
          ware_density_kg_m3: wareDensity,
        });
        if (requestSeqRef.current !== seq) return;
        setResult(res);
      } catch (err) {
        if (requestSeqRef.current !== seq) return;
        setEvalError(err);
      } finally {
        if (requestSeqRef.current === seq) {
          setEvaluating(false);
        }
      }
    },
    [],
  );

  useEffect(() => {
    if (!autoEvaluate || (segments.length === 0 && !selectedPresetId)) return;
    const timer = window.setTimeout(() => {
      void runEvaluation(
        segments,
        selectedPresetId,
        scheduleName,
        ambientC,
        shelfClearanceM,
        wareDensityKgM3,
        trimmedSource,
        resolve,
      );
    }, 120);
    return () => window.clearTimeout(timer);
  }, [
    autoEvaluate,
    segments,
    selectedPresetId,
    scheduleName,
    ambientC,
    shelfClearanceM,
    wareDensityKgM3,
    trimmedSource,
    resolve,
    runEvaluation,
  ]);

  const handlePresetChange = (presetId: string) => {
    setSelectedPresetId(presetId);
    const found: V2SchedulePreset | undefined = presets.data?.find((p) => p.id === presetId);
    if (found) {
      setScheduleName(found.name);
      setSegments(cloneSegments(found.segments));
    }
  };

  const updateSegment = (index: number, patch: Partial<V2ScheduleSegmentInput>) => {
    setSegments((prev) => prev.map((seg, i) => (i === index ? { ...seg, ...patch } : seg)));
  };

  const removeSegment = (index: number) => {
    setSegments((prev) => prev.filter((_, i) => i !== index));
  };

  const addSegment = () => {
    setSegments((prev) => {
      const last = prev[prev.length - 1];
      const nextTarget = last ? Math.min(last.target_temp_c + 100, 1320) : 600;
      return [
        ...prev,
        {
          label: `Segment ${prev.length + 1}`,
          target_temp_c: nextTarget,
          rate_c_per_hr: 80,
          hold_hr: 0,
          segment_type: "ramp",
        },
      ];
    });
  };

  const chartSeries = useMemo<Series[]>(() => {
    if (!result) return [];
    const toDisplayTemp = (tempC: number) =>
      units === "imperial" ? (tempC * 9) / 5 + 32 : tempC;
    return [
      {
        label: `Target (${tempUnit(units)})`,
        colour: "#b45309",
        points: result.schedule.points.map((pt) => [pt.time_hr, toDisplayTemp(pt.temp_c)]),
      },
    ];
  }, [result, units]);

  const handleCopyProgram = async () => {
    if (!result) return;
    const text = result.schedule.controller_program;
    if (!navigator.clipboard?.writeText) {
      setCopyStatus("Clipboard unavailable — copy from the program preview below.");
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      setCopyStatus("Controller program copied to clipboard.");
    } catch {
      setCopyStatus("Could not access clipboard — copy from the program preview below.");
    }
  };

  return (
    <div className="schedule-panel">
      <h3>Schedule &amp; Furniture Planner</h3>

      {presets.isPending && <p className="muted">Loading firing presets…</p>}
      {presets.isError && <ErrorAlert error={presets.error} />}

      <div className="toolbar">
        <label className="field">
          <span>Preset</span>
          <select
            aria-label="Schedule preset"
            value={selectedPresetId}
            onChange={(e) => handlePresetChange(e.target.value)}
          >
            {(presets.data ?? []).map((preset) => (
              <option key={preset.id} value={preset.id}>
                {preset.name}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Schedule name</span>
          <input
            type="text"
            aria-label="Schedule name"
            value={scheduleName}
            onChange={(e) => setScheduleName(e.target.value)}
          />
        </label>

        <label className="field">
          <span>{isImp ? "Ambient (°F)" : "Ambient (°C)"}</span>
          <UnitNumberInput
            ariaLabel={isImp ? "Ambient temperature (°F)" : "Ambient temperature (°C)"}
            valueSI={ambientC}
            onChangeSI={(v) => {
              if (v !== null && Number.isFinite(v)) setAmbientC(v);
            }}
            toDisplay={(c) => cToTemp(c, units)}
            fromDisplay={(v) => tempToC(v, units)}
            precision={1}
            allowNull={false}
          />
        </label>

        <label className="v2-toggle">
          <input
            type="checkbox"
            checked={autoEvaluate}
            onChange={(e) => setAutoEvaluate(e.target.checked)}
          />
          Auto-evaluate
        </label>

        <button
          type="button"
          disabled={evaluating || (segments.length === 0 && !selectedPresetId)}
          onClick={() =>
            void runEvaluation(
              segments,
              selectedPresetId,
              scheduleName,
              ambientC,
              shelfClearanceM,
              wareDensityKgM3,
              trimmedSource,
              resolve,
            )
          }
        >
          {evaluating ? "Evaluating…" : "Re-evaluate"}
        </button>
      </div>

      {trimmedSource.length > 0 && (
        <div className="toolbar">
          <label className="field">
            <span>{`Shelf clearance (${lengthUnit})`}</span>
            <UnitNumberInput
              ariaLabel={`Shelf clearance (${lengthUnit})`}
              valueSI={shelfClearanceM}
              onChangeSI={(v) => {
                if (v !== null && Number.isFinite(v) && v > 0) setShelfClearanceM(v);
              }}
              toDisplay={(m) => mToLength(m, lengthUnit)}
              fromDisplay={(v) => lengthToM(v, lengthUnit)}
              min={lengthUnit === "in" ? "2" : lengthUnit === "ft" ? "0.15" : "0.05"}
              step={lengthUnit === "in" ? "0.5" : "0.01"}
              precision={lengthUnit === "in" ? 1 : 3}
              allowNull={false}
            />
          </label>
          <label className="field">
            <span>{isImp ? "Ware density (lb/ft³)" : "Ware density (kg/m³)"}</span>
            <UnitNumberInput
              ariaLabel={isImp ? "Ware density (lb/ft³)" : "Ware density (kg/m³)"}
              valueSI={wareDensityKgM3}
              onChangeSI={(v) => {
                if (v !== null && Number.isFinite(v) && v >= 0) setWareDensityKgM3(v);
              }}
              toDisplay={(kgm3) => (isImp ? kgm3 * 0.062427960576 : kgm3)}
              fromDisplay={(v) => (isImp ? v / 0.062427960576 : v)}
              min="0"
              step={isImp ? "1" : "10"}
              precision={1}
              allowNull={false}
            />
          </label>
        </div>
      )}

      <table className="schedule-table">
        <thead>
          <tr>
            <th>Segment</th>
            <th>Type</th>
            <th className="number">{isImp ? "Target (°F)" : "Target (°C)"}</th>
            <th className="number">{isImp ? "Rate (°F/hr)" : "Rate (°C/hr)"}</th>
            <th className="number">Hold (hr)</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          {segments.map((seg, idx) => (
            <tr key={idx}>
              <td>
                <input
                  type="text"
                  aria-label={`Segment ${idx + 1} label`}
                  value={seg.label}
                  onChange={(e) => updateSegment(idx, { label: e.target.value })}
                />
              </td>
              <td>
                <select
                  aria-label={`Segment ${idx + 1} type`}
                  value={seg.segment_type ?? "ramp"}
                  onChange={(e) =>
                    updateSegment(idx, {
                      segment_type: e.target.value as "ramp" | "hold" | "cool",
                    })
                  }
                >
                  <option value="ramp">ramp</option>
                  <option value="hold">hold</option>
                  <option value="cool">cool</option>
                </select>
              </td>
              <td className="number">
                <UnitNumberInput
                  ariaLabel={`Segment ${idx + 1} target ${tempUnit(units)}`}
                  valueSI={seg.target_temp_c}
                  onChangeSI={(v) => {
                    if (v !== null && Number.isFinite(v)) updateSegment(idx, { target_temp_c: v });
                  }}
                  toDisplay={(c) => cToTemp(c, units)}
                  fromDisplay={(v) => tempToC(v, units)}
                  precision={0}
                  allowNull={false}
                />
              </td>
              <td className="number">
                <UnitNumberInput
                  ariaLabel={`Segment ${idx + 1} rate ${isImp ? "°F/hr" : "°C/hr"}`}
                  valueSI={seg.rate_c_per_hr ?? null}
                  onChangeSI={(v) => updateSegment(idx, { rate_c_per_hr: v })}
                  toDisplay={(r) => cRateToDisplay(r, units)}
                  fromDisplay={(v) => displayRateToC(v, units)}
                  precision={0}
                  allowNull
                />
              </td>
              <td className="number">
                <input
                  type="number"
                  min="0"
                  step="0.1"
                  aria-label={`Segment ${idx + 1} hold hr`}
                  value={seg.hold_hr ?? 0}
                  onChange={(e) => {
                    const v = Number(e.target.value);
                    if (Number.isFinite(v) && v >= 0) updateSegment(idx, { hold_hr: v });
                  }}
                />
              </td>
              <td>
                <button
                  type="button"
                  className="secondary"
                  aria-label={`Remove segment ${idx + 1}`}
                  disabled={segments.length <= 1}
                  onClick={() => removeSegment(idx)}
                >
                  Remove
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="plan-actions">
        <button type="button" className="secondary" onClick={addSegment}>
          Add segment
        </button>
      </div>

      {evalError != null && <ErrorAlert error={evalError} />}

      {result && (
        <>
          <div className="schedule-summary">
            <h4>
              {result.schedule.name}{" "}
              {result.schedule.estimated_cone && (
                <span className="pill">{result.schedule.estimated_cone}</span>
              )}
            </h4>
            <dl className="rows">
              <div>
                <dt>Total duration</dt>
                <dd>{formatNumber(result.schedule.total_duration_hr)} hr</dd>
              </div>
              <div>
                <dt>Peak temperature</dt>
                <dd>{formatValue(result.schedule.peak_temp_c, "°C", units)}</dd>
              </div>
              <div>
                <dt>Orton cone equivalent</dt>
                <dd>{result.schedule.estimated_cone ?? "—"}</dd>
              </div>
            </dl>
          </div>

          {chartSeries.length > 0 && result.schedule.points.length > 0 && (
            <LineChart
              title={`Firing curve — ${result.schedule.name}`}
              xLabel="Time (hr)"
              yLabel={`Temperature (${tempUnit(units)})`}
              series={chartSeries}
            />
          )}

          {result.furniture && (
            <section className="castable-card">
              <h4>Kiln Furniture &amp; Stacking Layout</h4>
              <dl className="rows">
                <div>
                  <dt>Shelves per layer</dt>
                  <dd>{formatNumber(result.furniture.shelves_per_layer)}</dd>
                </div>
                <div>
                  <dt>Shelf layers</dt>
                  <dd>{formatNumber(result.furniture.shelf_layers)}</dd>
                </div>
                <div>
                  <dt>Total shelves</dt>
                  <dd>{formatNumber(result.furniture.total_shelves)}</dd>
                </div>
                <div>
                  <dt>Posts required</dt>
                  <dd>{formatNumber(result.furniture.post_count)}</dd>
                </div>
                <div>
                  <dt>Shelf size</dt>
                  <dd>
                    {formatLengthM(result.furniture.shelf_width_m, units)} ×{" "}
                    {formatLengthM(result.furniture.shelf_depth_m, units)}
                  </dd>
                </div>
                <div>
                  <dt>Stacking volume</dt>
                  <dd>{formatValue(result.furniture.stacking_volume_m3, "m³", units)}</dd>
                </div>
                <div>
                  <dt>Furniture mass</dt>
                  <dd>{formatValue(result.furniture.furniture_mass_kg, "kg", units)}</dd>
                </div>
                <div>
                  <dt>Ware mass</dt>
                  <dd>{formatValue(result.furniture.ware_mass_kg, "kg", units)}</dd>
                </div>
                <div>
                  <dt>Total thermal load</dt>
                  <dd>{formatValue(result.furniture.total_thermal_load_kg, "kg", units)}</dd>
                </div>
              </dl>
              {result.furniture.notes.length > 0 && (
                <ul className="muted">
                  {result.furniture.notes.map((note, idx) => (
                    <li key={idx}>{note}</li>
                  ))}
                </ul>
              )}
            </section>
          )}

          <section className="castable-card">
            <div className="plan-actions">
              <h4>Controller Program (Bartlett / Skutt)</h4>
              <button
                type="button"
                className="secondary"
                onClick={() => void handleCopyProgram()}
              >
                Copy program
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() =>
                  downloadTextFile(
                    `${slugifyName(result.schedule.name)}.txt`,
                    result.schedule.controller_program,
                    "text/plain;charset=utf-8",
                  )
                }
              >
                Download .txt
              </button>
            </div>
            {copyStatus && <p className="muted">{copyStatus}</p>}
            <pre className="controller-program">{result.schedule.controller_program}</pre>
          </section>

          {result.schedule.notes.length > 0 && (
            <ul className="muted">
              {result.schedule.notes.map((note, idx) => (
                <li key={idx}>{note}</li>
              ))}
            </ul>
          )}
        </>
      )}

      {source && <FiringLogCalibrationCard source={source} onCompare={compareV2FiringLog} />}
    </div>
  );
}
