// Factual no-flags summary and time-series charts for an Engine v2 transient firing.
import type { V2FiringPoint, V2FiringSummary } from "../api";
import { energyFromJ, tempFromK, tempUnit, useUnits } from "../units";
import { LineChart, type Series } from "./LineChart";

/** "5 h 24 min" from hours. */
function hours(h: number): string {
  const whole = Math.floor(h);
  const minutes = Math.round((h - whole) * 60);
  return minutes === 60 ? `${whole + 1} h 00 min` : `${whole} h ${String(minutes).padStart(2, "0")} min`;
}

function signed(value: number, digits: number): string {
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${value.toFixed(digits)}`;
}

function sumEnergyJ(energyJ: Record<string, number>): number {
  return Object.values(energyJ).reduce((sum, v) => (Number.isFinite(v) && v > 0 ? sum + v : sum), 0);
}

export interface FiringComparison {
  label: string;
  summary: V2FiringSummary;
  points: V2FiringPoint[];
}

/** Render Engine v2 firing headline numbers and temperature / combustion-ratio curves. */
export function V2FiringChart({
  summary,
  points,
  compare,
}: {
  summary: V2FiringSummary;
  points: V2FiringPoint[];
  compare?: FiringComparison;
}) {
  const { units } = useUnits();
  const tUnit = tempUnit(units);

  const tempSeries: Series[] = [
    ...(points.length > 0
      ? [
          {
            label: `Gas temperature (${tUnit})`,
            colour: "#b44323",
            points: points.map((p): [number, number] => [p.time_s / 3600, tempFromK(p.t_gas_k, units)]),
          },
          {
            label: `Setting temperature (${tUnit})`,
            colour: "#1d5fa7",
            points: points.map((p): [number, number] => [p.time_s / 3600, tempFromK(p.t_setting_k, units)]),
            dashed: true,
          },
        ]
      : []),
    ...(compare && compare.points.length > 0
      ? [
          {
            label: `${compare.label}: Gas temperature (${tUnit})`,
            colour: "#0e7490",
            points: compare.points.map((p): [number, number] => [p.time_s / 3600, tempFromK(p.t_gas_k, units)]),
          },
          {
            label: `${compare.label}: Setting temperature (${tUnit})`,
            colour: "#64748b",
            points: compare.points.map((p): [number, number] => [p.time_s / 3600, tempFromK(p.t_setting_k, units)]),
            dashed: true,
          },
        ]
      : []),
  ];

  const airPoints = points
    .filter((p) => Number.isFinite(p.air_share))
    .map((p): [number, number] => [p.time_s / 3600, p.air_share]);
  const lamPoints = points
    .filter((p): p is V2FiringPoint & { lam: number } => p.lam !== null && Number.isFinite(p.lam))
    .map((p): [number, number] => [p.time_s / 3600, p.lam]);

  const compareAirPoints = (compare?.points ?? [])
    .filter((p) => Number.isFinite(p.air_share))
    .map((p): [number, number] => [p.time_s / 3600, p.air_share]);
  const compareLamPoints = (compare?.points ?? [])
    .filter((p): p is V2FiringPoint & { lam: number } => p.lam !== null && Number.isFinite(p.lam))
    .map((p): [number, number] => [p.time_s / 3600, p.lam]);

  const draftSeries: Series[] = [
    ...(airPoints.length > 0
      ? [{ label: "Air share (required / available)", colour: "#2f6b4f", points: airPoints }]
      : []),
    ...(lamPoints.length > 0
      ? [{ label: "Excess air λ", colour: "#7a4d9b", points: lamPoints, dashed: true }]
      : []),
    ...(compareAirPoints.length > 0
      ? [{ label: `${compare!.label}: Air share`, colour: "#0e7490", points: compareAirPoints }]
      : []),
    ...(compareLamPoints.length > 0
      ? [{ label: `${compare!.label}: Excess air λ`, colour: "#64748b", points: compareLamPoints, dashed: true }]
      : []),
  ];

  const energyEntries = Object.entries(summary.energy_j);
  const totalEnergyJ = sumEnergyJ(summary.energy_j);

  const deltaTemp = compare
    ? tempFromK(summary.peak_gas_k, units) - tempFromK(compare.summary.peak_gas_k, units)
    : 0;
  const deltaEnergy = compare
    ? energyFromJ(totalEnergyJ - sumEnergyJ(compare.summary.energy_j), units)
    : null;
  const deltaMin = compare ? (summary.duration_s - compare.summary.duration_s) / 60 : 0;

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
              {tempFromK(summary.peak_gas_k, units).toFixed(0)} {tUnit} ({summary.peak_gas_k.toFixed(1)} K)
            </dd>
          </div>
          <div>
            <dt>Peak setting</dt>
            <dd>
              {tempFromK(summary.peak_setting_k, units).toFixed(0)} {tUnit} ({summary.peak_setting_k.toFixed(1)} K)
            </dd>
          </div>
          {energyEntries.map(([name, joules]) => {
            const converted = energyFromJ(joules, units);
            return (
              <div key={name}>
                <dt>Energy ({name})</dt>
                <dd>
                  {converted.value.toFixed(2)} {converted.unit}
                </dd>
              </div>
            );
          })}
          {compare && deltaEnergy && (
            <div>
              <dt>Comparison ({compare.label})</dt>
              <dd>
                Δ duration {signed(deltaMin, 0)} min, Δ peak gas {signed(deltaTemp, 0)} {tUnit}, Δ energy{" "}
                {signed(deltaEnergy.value, 2)} {deltaEnergy.unit}
              </dd>
            </div>
          )}
        </dl>

        {energyEntries.length > 0 && totalEnergyJ > 0 && (
          <div className="energy-bars">
            {energyEntries.map(([name, joules]) => {
              const converted = energyFromJ(joules, units);
              const pct = Math.max(0, Math.min(100, (joules / totalEnergyJ) * 100));
              return (
                <div key={name} className="energy-bar-row">
                  <div className="energy-bar-head">
                    <span>{name}</span>
                    <span>
                      {converted.value.toFixed(2)} {converted.unit} ({pct.toFixed(0)}%)
                    </span>
                  </div>
                  <div className="energy-bar-track">
                    <div className="energy-bar-fill" style={{ width: `${pct.toFixed(1)}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {tempSeries.length > 0 && (
        <LineChart title="Temperatures" xLabel="Time (h)" yLabel={tUnit} series={tempSeries} />
      )}
      {draftSeries.length > 0 && (
        <LineChart title="Air and combustion ratio" xLabel="Time (h)" yLabel="Ratio" series={draftSeries} />
      )}
    </div>
  );
}
