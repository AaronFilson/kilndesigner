// Controller firing-log upload/paste card, calibration metrics, and inline SVG overlay chart.
import { type ChangeEvent, useMemo, useState } from "react";

import { cToTemp, tempUnit, useUnits } from "../units";
import { extent, linePath, type Series, ticks } from "./LineChart";
import { ErrorAlert } from "./Problems";

export type FiringLogFormatHint =
  | "auto"
  | "kiln_controller_json"
  | "kiln_controller_csv"
  | "bartlett_genesis_csv"
  | "kilnlink_csv";

export interface FiringLogTracePointData {
  time_hr: number;
  measured_c: number;
  predicted_c: number;
  calibrated_c: number;
}

export interface FiringLogComparisonData {
  format_name: string;
  point_count: number;
  duration_hours: number;
  rmse_k: number;
  rmse_f: number;
  max_abs_error_k: number;
  measured_peak_c: number;
  predicted_peak_c: number;
  ramp_rate_mae_c_hr: number;
  calibrated: boolean;
  conductivity_scale: number;
  loss_scale: number;
  calibrated_rmse_k: number;
  calibrated_rmse_f: number;
  warnings: string[];
  trace: FiringLogTracePointData[];
}

export interface FiringLogComparePayload {
  source: string;
  logText: string;
  formatHint: FiringLogFormatHint;
  calibrate: boolean;
}

export interface FiringLogCalibrationCardProps {
  source: string;
  onCompare?: (payload: FiringLogComparePayload) => Promise<FiringLogComparisonData>;
  initialResult?: FiringLogComparisonData | null;
}

const FORMAT_OPTIONS: { value: FiringLogFormatHint; label: string }[] = [
  { value: "auto", label: "Auto-detect" },
  { value: "kiln_controller_json", label: "kiln-controller JSON" },
  { value: "kiln_controller_csv", label: "kiln-controller CSV" },
  { value: "bartlett_genesis_csv", label: "Bartlett Genesis CSV" },
  { value: "kilnlink_csv", label: "Skutt KilnLink CSV" },
];

const SVG_W = 580;
const SVG_H = 220;
const PAD = { left: 54, right: 16, top: 12, bottom: 34 };

function formatDeltaTemp(deltaC: number, units: "metric" | "imperial"): string {
  const val = units === "imperial" ? deltaC * 1.8 : deltaC;
  const prefix = val > 0 ? "+" : "";
  return `${prefix}${val.toFixed(1)} ${tempUnit(units)}`;
}

function formatRate(rateCPerHr: number, units: "metric" | "imperial"): string {
  const val = units === "imperial" ? rateCPerHr * 1.8 : rateCPerHr;
  return `${val.toFixed(1)} ${tempUnit(units)}/hr`;
}

/** Card for ingesting controller firing logs, calibrating wall/loss scales, and plotting T(t) overlays. */
export function FiringLogCalibrationCard({
  source,
  onCompare,
  initialResult = null,
}: FiringLogCalibrationCardProps) {
  const { units } = useUnits();
  const tUnit = tempUnit(units);

  const [formatHint, setFormatHint] = useState<FiringLogFormatHint>("auto");
  const [logText, setLogText] = useState<string>("");
  const [fileName, setFileName] = useState<string | null>(null);
  const [calibrate, setCalibrate] = useState<boolean>(true);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<FiringLogComparisonData | null>(initialResult);

  const handleFileUpload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setError(null);
    try {
      const content = await file.text();
      setLogText(content);
      setFileName(file.name);
    } catch (err) {
      setError(err);
    }
  };

  const handleCompare = async () => {
    const trimmed = logText.trim();
    if (!trimmed) {
      setError(new Error("Upload a firing log file or paste log contents first."));
      return;
    }
    if (!onCompare) {
      setError(new Error("Firing-log comparison service is not configured."));
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await onCompare({
        source,
        logText: trimmed,
        formatHint,
        calibrate,
      });
      setResult(res);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  };

  const chartSeries = useMemo<Series[]>(() => {
    if (!result || result.trace.length === 0) return [];
    const base: Series[] = [
      {
        label: `Measured (${tUnit})`,
        colour: "#0f766e",
        points: result.trace.map((pt): [number, number] => [
          pt.time_hr,
          cToTemp(pt.measured_c, units),
        ]),
      },
      {
        label: `Baseline v2 (${tUnit})`,
        colour: "#b45309",
        dashed: true,
        points: result.trace.map((pt): [number, number] => [
          pt.time_hr,
          cToTemp(pt.predicted_c, units),
        ]),
      },
    ];
    if (result.calibrated) {
      base.push({
        label: `Calibrated (${tUnit})`,
        colour: "#1d4ed8",
        points: result.trace.map((pt): [number, number] => [
          pt.time_hr,
          cToTemp(pt.calibrated_c, units),
        ]),
      });
    }
    return base;
  }, [result, tUnit, units]);

  const plotW = SVG_W - PAD.left - PAD.right;
  const plotH = SVG_H - PAD.top - PAD.bottom;
  const xs = extent(chartSeries, 0, false);
  const ys = extent(chartSeries, 1, true);
  const px = (x: number) => ((x - xs[0]) / (xs[1] - xs[0])) * plotW;
  const py = (y: number) => plotH - ((y - ys[0]) / (ys[1] - ys[0])) * plotH;

  return (
    <section className="castable-card firing-log-card" aria-label="Firing-log calibration">
      <h4>Firing-Log Overlay &amp; Calibration</h4>

      <div className="toolbar">
        <label className="field">
          <span>Log format</span>
          <select
            aria-label="Firing log format"
            value={formatHint}
            onChange={(e) => setFormatHint(e.target.value as FiringLogFormatHint)}
          >
            {FORMAT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span>Upload log file</span>
          <input
            type="file"
            aria-label="Upload firing log file"
            accept=".json,.csv,.txt"
            onChange={(e) => void handleFileUpload(e)}
          />
        </label>

        <label className="v2-toggle">
          <input
            type="checkbox"
            checked={calibrate}
            onChange={(e) => setCalibrate(e.target.checked)}
          />
          Calibrate wall parameters
        </label>

        <button type="button" disabled={loading} onClick={() => void handleCompare()}>
          {loading ? "Comparing…" : "Compare firing log"}
        </button>
      </div>

      {fileName && <p className="muted">Loaded file: {fileName}</p>}

      <label className="field" style={{ display: "block", marginBottom: "0.75rem" }}>
        <span>Paste firing log (JSON or CSV)</span>
        <textarea
          aria-label="Firing log text"
          rows={5}
          style={{ width: "100%", fontFamily: "monospace" }}
          placeholder="Paste kiln-controller JSON/CSV, Bartlett Genesis CSV, or Skutt KilnLink CSV..."
          value={logText}
          onChange={(e) => setLogText(e.target.value)}
        />
      </label>

      {error != null && <ErrorAlert error={error} />}

      {result && (
        <div className="firing-log-result">
          <dl className="rows">
            <div>
              <dt>Detected format</dt>
              <dd>{result.format_name}</dd>
            </div>
            <div>
              <dt>Points / Duration</dt>
              <dd>
                {result.point_count} pts / {result.duration_hours.toFixed(2)} hr
              </dd>
            </div>
            <div>
              <dt>Baseline RMSE</dt>
              <dd>
                {result.rmse_f.toFixed(1)} °F / {result.rmse_k.toFixed(1)} °C
              </dd>
            </div>
            {result.calibrated && (
              <div>
                <dt>Calibrated RMSE</dt>
                <dd>
                  {result.calibrated_rmse_f.toFixed(1)} °F / {result.calibrated_rmse_k.toFixed(1)} °C
                </dd>
              </div>
            )}
            <div>
              <dt>Peak delta (pred − meas)</dt>
              <dd>{formatDeltaTemp(result.predicted_peak_c - result.measured_peak_c, units)}</dd>
            </div>
            <div>
              <dt>Ramp MAE</dt>
              <dd>{formatRate(result.ramp_rate_mae_c_hr, units)}</dd>
            </div>
            <div>
              <dt>Conductivity scale</dt>
              <dd>{result.conductivity_scale.toFixed(3)}</dd>
            </div>
            <div>
              <dt>Loss scale</dt>
              <dd>{result.loss_scale.toFixed(3)}</dd>
            </div>
          </dl>

          {result.warnings.length > 0 && (
            <ul className="muted" aria-label="Log ingestion warnings">
              {result.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          )}

          {chartSeries.length > 0 && (
            <figure className="chart">
              <figcaption>{`Temperature overlay (${tUnit})`}</figcaption>
              <svg
                viewBox={`0 0 ${SVG_W} ${SVG_H}`}
                style={{ width: "100%", height: "auto" }}
                role="img"
                aria-label={`Firing log overlay chart (${tUnit})`}
              >
                <g transform={`translate(${PAD.left},${PAD.top})`}>
                  {ticks(ys[0], ys[1]).map((tick) => (
                    <g key={`y-${tick}`}>
                      <line x1={0} x2={plotW} y1={py(tick)} y2={py(tick)} className="grid" />
                      <text x={-6} y={py(tick)} textAnchor="end" dominantBaseline="middle">
                        {tick.toLocaleString()}
                      </text>
                    </g>
                  ))}
                  {ticks(xs[0], xs[1]).map((tick) => (
                    <text key={`x-${tick}`} x={px(tick)} y={plotH + 16} textAnchor="middle">
                      {tick.toLocaleString()}
                    </text>
                  ))}
                  {chartSeries.map((s) => (
                    <path
                      key={s.label}
                      d={linePath(s.points, xs, ys, plotW, plotH)}
                      fill="none"
                      stroke={s.colour}
                      strokeWidth={2}
                      strokeDasharray={s.dashed ? "5 4" : undefined}
                    >
                      <title>{s.label}</title>
                    </path>
                  ))}
                  <text x={plotW / 2} y={plotH + 30} textAnchor="middle" className="axis-label">
                    Time (hr)
                  </text>
                  <text
                    transform={`translate(-44,${plotH / 2}) rotate(-90)`}
                    textAnchor="middle"
                    className="axis-label"
                  >
                    {`Temperature (${tUnit})`}
                  </text>
                </g>
              </svg>
              <ul className="legend">
                {chartSeries.map((s) => (
                  <li key={s.label}>
                    <span className="swatch" style={{ background: s.colour }} /> {s.label}
                  </li>
                ))}
              </ul>
            </figure>
          )}
        </div>
      )}
    </section>
  );
}
