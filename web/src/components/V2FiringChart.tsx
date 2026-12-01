// Factual no-flags summary and time-series charts for an Engine v2 transient firing.
import type { V2FiringPoint, V2FiringSummary } from "../api";
import { LineChart, type Series } from "./LineChart";

const toC = (k: number) => k - 273.15;

/** "5 h 24 min" from hours. */
function hours(h: number): string {
  const whole = Math.floor(h);
  const minutes = Math.round((h - whole) * 60);
  return minutes === 60 ? `${whole + 1} h 00 min` : `${whole} h ${String(minutes).padStart(2, "0")} min`;
}

/** Render Engine v2 firing headline numbers and temperature / combustion-ratio curves. */
export function V2FiringChart({
  summary,
  points,
}: {
  summary: V2FiringSummary;
  points: V2FiringPoint[];
}) {
  const tempSeries: Series[] =
    points.length > 0
      ? [
          {
            label: "Gas temperature (°C)",
            colour: "#b44323",
            points: points.map((p) => [p.time_s / 3600, toC(p.t_gas_k)]),
          },
          {
            label: "Setting temperature (°C)",
            colour: "#1d5fa7",
            points: points.map((p) => [p.time_s / 3600, toC(p.t_setting_k)]),
            dashed: true,
          },
        ]
      : [];

  const airPoints = points
    .filter((p) => Number.isFinite(p.air_share))
    .map((p): [number, number] => [p.time_s / 3600, p.air_share]);
  const lamPoints = points
    .filter((p): p is V2FiringPoint & { lam: number } => p.lam !== null && Number.isFinite(p.lam))
    .map((p): [number, number] => [p.time_s / 3600, p.lam]);

  const draftSeries: Series[] = [
    ...(airPoints.length > 0
      ? [{ label: "Air share (required / available)", colour: "#2f6b4f", points: airPoints }]
      : []),
    ...(lamPoints.length > 0
      ? [{ label: "Excess air λ", colour: "#7a4d9b", points: lamPoints, dashed: true }]
      : []),
  ];

  const energyEntries = Object.entries(summary.energy_j);

  return (
    <div className="report v2-firing-report">
      <section>
        <h3>Engine v2 transient firing</h3>
        <dl className="rows">
          <div>
            <dt>Status</dt>
            <dd>{summary.completed ? "complete" : "incomplete"}</dd>
          </div>
          {summary.message && (
            <div>
              <dt>Summary</dt>
              <dd>{summary.message}</dd>
            </div>
          )}
          <div>
            <dt>Duration</dt>
            <dd>
              {hours(summary.duration_s / 3600)} ({Math.round(summary.duration_s)} s)
            </dd>
          </div>
          <div>
            <dt>Peak gas</dt>
            <dd>
              {toC(summary.peak_gas_k).toFixed(0)} °C ({summary.peak_gas_k.toFixed(1)} K)
            </dd>
          </div>
          <div>
            <dt>Peak setting</dt>
            <dd>
              {toC(summary.peak_setting_k).toFixed(0)} °C ({summary.peak_setting_k.toFixed(1)} K)
            </dd>
          </div>
          {energyEntries.map(([name, joules]) => (
            <div key={name}>
              <dt>Energy ({name})</dt>
              <dd>{(joules / 3_600_000).toFixed(2)} kWh</dd>
            </div>
          ))}
        </dl>
      </section>

      {tempSeries.length > 0 && (
        <LineChart title="Temperatures" xLabel="Time (h)" yLabel="°C" series={tempSeries} />
      )}
      {draftSeries.length > 0 && (
        <LineChart title="Air and combustion ratio" xLabel="Time (h)" yLabel="Ratio" series={draftSeries} />
      )}
    </div>
  );
}
