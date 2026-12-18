// Factual no-flags presentation of an Engine v2 V2Report (ADR 0017 decision 3).
import { useState } from "react";

import type { V2Band, V2MissingField, V2Report, V2Step } from "../api";
import { convertMetricValue, formatBand, formatValue, type UnitSystem, useUnits } from "../units";
import { V2FiringChart } from "./V2FiringChart";

function standingText(value: boolean | null): string {
  if (value === true) return "stands";
  if (value === false) return "does not stand";
  return "not modelled";
}

function humanizeKey(key: string): string {
  const text = key.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function metricRows(
  numbers: Record<string, number>,
  bands: Record<string, V2Band>,
  units: Record<string, string>,
  system: UnitSystem,
): [string, string][] {
  const rows: [string, string][] = [];
  for (const [key, value] of Object.entries(numbers)) {
    rows.push([humanizeKey(key), formatValue(value, units[key], system)]);
  }
  for (const [key, band] of Object.entries(bands)) {
    rows.push([humanizeKey(key), formatBand(band, units[key], system)]);
  }
  return rows;
}

function energyBreakdownEntries(
  numbers: Record<string, number>,
  units: Record<string, string>,
): [string, number, string | undefined][] {
  const items: [string, number, string | undefined][] = [];
  for (const [key, value] of Object.entries(numbers)) {
    const unit = units[key];
    if (
      Number.isFinite(value) &&
      value >= 0 &&
      (unit === "J" || unit === "W" || /(?:energy|loss)/i.test(key))
    ) {
      items.push([key, value, unit]);
    }
  }
  if (items.length < 2) return [];
  const total = items.reduce((sum, [, v]) => sum + v, 0);
  return total > 0 ? items : [];
}

function collectMissing(report: V2Report): V2MissingField[] {
  const all = [
    ...report.missing,
    ...(report.statics?.missing ?? []),
    ...(report.heat?.missing ?? []),
  ];
  const seen = new Set<string>();
  const out: V2MissingField[] = [];
  for (const item of all) {
    const key = `${item.path}\0${item.reason}`;
    if (!seen.has(key)) {
      seen.add(key);
      out.push(item);
    }
  }
  return out;
}

/** How many open values are listed before the rest fold away: a starter leaves a few, a kiln
 * transcribed from a book can leave hundreds. */
const MISSING_SHOWN = 6;

/** An open value as it is listed: its place in the design, when the reason does not say it. */
interface OpenValue {
  path: string | null;
  reason: string;
}

/**
 * The open values as sentences, each once. The engine's reason often starts by repeating the
 * path, and two paths (a wall, and that wall's first layer) can carry the same reason.
 */
function openValues(items: V2MissingField[]): OpenValue[] {
  const seen = new Set<string>();
  const out: OpenValue[] = [];
  for (const item of items) {
    const reason = item.reason === "missing from KilnSpec" ? "not given in the design" : item.reason;
    const path = reason.startsWith(item.path) ? null : item.path;
    const key = `${path ?? ""}\0${reason}`;
    if (!seen.has(key)) {
      seen.add(key);
      out.push({ path, reason });
    }
  }
  return out;
}

function MissingList({ items }: { items: OpenValue[] }) {
  return (
    <ul className="v2-missing">
      {items.map(({ path, reason }, i) => (
        <li key={i}>
          {path && (
            <>
              <code>{path}</code> —{" "}
            </>
          )}
          {reason}
        </li>
      ))}
    </ul>
  );
}

function Rows({ rows }: { rows: [string, string][] }) {
  return (
    <dl className="rows">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function stepMatches(step: V2Step, query: string): boolean {
  if (!query) return true;
  const q = query.toLowerCase();
  if (
    step.name.toLowerCase().includes(q) ||
    step.value.toLowerCase().includes(q) ||
    (step.formula?.toLowerCase().includes(q) ?? false) ||
    (step.reference?.toLowerCase().includes(q) ?? false) ||
    (step.note?.toLowerCase().includes(q) ?? false)
  ) {
    return true;
  }
  if (step.inputs) {
    return Object.entries(step.inputs).some(
      ([k, v]) => k.toLowerCase().includes(q) || v.toLowerCase().includes(q),
    );
  }
  return false;
}

function StepsDetails({ steps, summary }: { steps: V2Step[]; summary: string }) {
  const [filter, setFilter] = useState("");
  if (steps.length === 0) return null;
  const visible = steps.filter((s) => stepMatches(s, filter.trim()));
  return (
    <details className="working">
      <summary>
        {summary} ({steps.length} {steps.length === 1 ? "step" : "steps"})
      </summary>
      <div className="steps-filter">
        <input
          type="search"
          aria-label={`Filter ${summary}`}
          placeholder="Filter steps…"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      </div>
      {visible.length === 0 ? (
        <p className="muted">No matching steps.</p>
      ) : (
        <ol>
          {visible.map((s, i) => (
            <li key={i}>
              <strong>{s.name}</strong> = {s.value}
              {s.formula && <code>{s.formula}</code>}
              {s.inputs && Object.keys(s.inputs).length > 0 && (
                <span className="muted">
                  {" "}
                  (
                  {Object.entries(s.inputs)
                    .map(([k, v]) => `${k}: ${v}`)
                    .join(", ")}
                  )
                </span>
              )}
              {s.reference && <cite>{s.reference}</cite>}
              {s.note && <span className="muted"> {s.note}</span>}
            </li>
          ))}
        </ol>
      )}
    </details>
  );
}

/** Neutral, no-flags rendering of a v2 statics and heat report (ADR 0017 decision 3). */
export function V2ReportView({ report }: { report: V2Report }) {
  const { units } = useUnits();
  const { statics, heat } = report;
  const missing = openValues(collectMissing(report));

  const staticsRows: [string, string][] = statics
    ? [
        ["Kind", statics.kind],
        ...Object.entries(statics.stands).map(
          ([state, value]): [string, string] => [`${humanizeKey(state)} state`, standingText(value)],
        ),
        ["All states", standingText(statics.all_stand)],
        ...metricRows(statics.numbers, statics.bands, statics.units, units),
      ]
    : [];

  const heatRows: [string, string][] = heat
    ? [
        ["Kind", heat.kind],
        [
          "Status",
          heat.completed === true
            ? "complete"
            : heat.completed === false
              ? "incomplete"
              : "partial / unmodelled",
        ],
        ...(heat.message ? ([["Summary", heat.message]] as [string, string][]) : []),
        ...metricRows(heat.numbers, heat.bands, heat.units, units),
      ]
    : [];

  const energyItems = heat ? energyBreakdownEntries(heat.numbers, heat.units) : [];
  const energyTotal = energyItems.reduce((sum, [, v]) => sum + v, 0);

  return (
    <div className="report v2-report">
      <section>
        <h3>{report.name}</h3>
        <Rows
          rows={[
            ["ID", report.id],
            ["Mode", report.mode],
            ...(report.resolved ? ([["Resolution", `Resolved (${report.choices?.length ?? 0} explicit choices)`]] as [string, string][]) : []),
          ]}
        />
      </section>

      {report.benchmarks && report.benchmarks.length > 0 && (
        <section>
          <h3>Reference Match Scorecard</h3>
          <table>
            <thead>
              <tr>
                <th>Metric</th>
                <th className="number">Printed</th>
                <th className="number">Predicted</th>
                <th className="number">Δ (%)</th>
                <th>Status</th>
                <th>Citation</th>
              </tr>
            </thead>
            <tbody>
              {report.benchmarks.map((b) => {
                const lo = convertMetricValue(b.printed_lo, b.unit, units);
                const hi = convertMetricValue(b.printed_hi, b.unit, units);
                const pred =
                  b.predicted !== null ? convertMetricValue(b.predicted, b.unit, units) : null;
                const suffix = lo.unit && lo.unit !== "1" ? ` ${lo.unit}` : "";
                return (
                  <tr key={b.metric}>
                    <td>{b.label}</td>
                    <td className="number">
                      {b.printed_lo === b.printed_hi
                        ? `${lo.value.toFixed(2)}${suffix}`
                        : `${lo.value.toFixed(2)}–${hi.value.toFixed(2)}${suffix}`}
                    </td>
                    <td className="number">
                      {pred !== null ? `${pred.value.toFixed(2)}${suffix}` : "not run"}
                    </td>
                    <td className="number">
                      {b.delta_pct !== null && b.delta_pct !== undefined
                        ? `${b.delta_pct > 0 ? "+" : ""}${b.delta_pct.toFixed(1)}%`
                        : "—"}
                    </td>
                    <td>
                      <span className="pill">{b.status}</span>
                    </td>
                    <td className="muted">{b.citation}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}

      {report.reference_cohort && (
        <section className="cohort-panel">
          <div className="cohort-header">
            <h3 style={{ margin: 0 }}>Reference Cohort Benchmark (Interpolation / Extrapolation)</h3>
            <span className={`cohort-pill cohort-pill--${report.reference_cohort.envelope_status}`}>
              {report.reference_cohort.envelope_status.replace("_", " ")} ·{" "}
              {report.reference_cohort.cohort_size} built kilns
            </span>
          </div>
          <p className="guide-note">{report.reference_cohort.summary}</p>
          {report.reference_cohort.metrics.length > 0 && (
            <div className="sheet-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Metric</th>
                    <th className="number">Yours</th>
                    <th className="number">P10–P90 (Min–Max)</th>
                    <th className="number">Δ Med</th>
                    <th>Envelope</th>
                    <th>Regime &amp; Guidance</th>
                  </tr>
                </thead>
                <tbody>
                  {report.reference_cohort.metrics.map((m) => {
                    const useLog = m.cohort_min > 0 && m.cohort_max / m.cohort_min >= 10;
                    const span = m.cohort_max - m.cohort_min;
                    const pos = (v: number) => {
                      if (useLog) {
                        const lo = Math.log(m.cohort_min);
                        const hi = Math.log(m.cohort_max);
                        const cur = Math.log(Math.max(v, m.cohort_min * 0.1));
                        return hi > lo
                          ? Math.max(0, Math.min(100, ((cur - lo) / (hi - lo)) * 100))
                          : 50;
                      }
                      return span > 1e-12
                        ? Math.max(0, Math.min(100, ((v - m.cohort_min) / span) * 100))
                        : 50;
                    };
                    const p10Pct = pos(m.cohort_p10);
                    const p90Pct = pos(m.cohort_p90);
                    const medPct = pos(m.cohort_median);
                    const userPct = pos(m.user_value);
                    const userDisp = convertMetricValue(m.user_value, m.unit, units);
                    const p10Disp = convertMetricValue(m.cohort_p10, m.unit, units).value;
                    const p90Disp = convertMetricValue(m.cohort_p90, m.unit, units).value;
                    const minDisp = convertMetricValue(m.cohort_min, m.unit, units).value;
                    const maxDisp = convertMetricValue(m.cohort_max, m.unit, units).value;
                    const unitSuffix =
                      userDisp.unit && userDisp.unit !== "1" ? ` ${userDisp.unit}` : "";
                    return (
                      <tr key={m.metric}>
                        <td>{m.label}</td>
                        <td className="number">
                          {userDisp.value.toFixed(2)}
                          {unitSuffix}
                        </td>
                        <td className="number">
                          {p10Disp.toFixed(2)}–{p90Disp.toFixed(2)} ({minDisp.toFixed(2)}–
                          {maxDisp.toFixed(2)})
                        </td>
                        <td className="number">
                          {m.delta_vs_median_pct !== null
                            ? `${m.delta_vs_median_pct > 0 ? "+" : ""}${m.delta_vs_median_pct.toFixed(1)}%`
                            : "—"}
                        </td>
                        <td>
                          <div className="cohort-range-track" aria-hidden="true">
                            <div
                              className="cohort-range-core"
                              style={{
                                left: `${p10Pct.toFixed(1)}%`,
                                width: `${Math.max(4, p90Pct - p10Pct).toFixed(1)}%`,
                              }}
                            />
                            <div
                              className="cohort-range-median"
                              style={{ left: `${medPct.toFixed(1)}%` }}
                            />
                            <div
                              className="cohort-range-marker"
                              style={{ left: `${userPct.toFixed(1)}%` }}
                            />
                          </div>
                        </td>
                        <td>
                          <span className={`cohort-pill cohort-pill--${m.regime}`}>
                            {m.regime.replace("_", " ")}
                          </span>{" "}
                          <span className="muted">{m.guidance}</span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {report.reference_cohort.neighbors.length > 0 && (
            <div className="cohort-neighbors">
              <h4>Nearest Built Reference Precedents</h4>
              <ul className="design-list">
                {report.reference_cohort.neighbors.map((n) => {
                  const volDisp = convertMetricValue(n.volume_m3, "m³", units);
                  return (
                    <li key={n.kiln_id}>
                      <div>
                        <strong>{n.name}</strong> (<code>{n.kiln_id}</code>) · Similarity{" "}
                        {(n.similarity_score * 100).toFixed(0)}%
                        <div className="catalog-meta">
                          <span className="pill">
                            {volDisp.value.toFixed(2)} {volDisp.unit}
                          </span>
                          {n.target_cone && <span className="pill">Cone {n.target_cone}</span>}
                          {n.printed_firing_hours && (
                            <span className="pill">
                              {n.printed_firing_hours[0]}–{n.printed_firing_hours[1]} h
                            </span>
                          )}
                          {n.shared_traits.slice(0, 3).map((t) => (
                            <span key={t} className="pill">
                              {t}
                            </span>
                          ))}
                        </div>
                      </div>
                      <span className="muted">{n.citation}</span>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </section>
      )}

      {report.spatial_cones && (
        <section>
          <h3>Spatial Cone Uniformity (2.5D Oseen)</h3>
          <Rows
            rows={[
              ["ΔCone spread", report.spatial_cones.delta_cone.toFixed(2)],
              [
                "Cone range",
                `${report.spatial_cones.cone_min.toFixed(2)}–${report.spatial_cones.cone_max.toFixed(2)}`,
              ],
              ["Hot spot", `${humanizeKey(report.spatial_cones.hot_spot)}`],
              ["Cold spot", `${humanizeKey(report.spatial_cones.cold_spot)}`],
              ["Draft regime", humanizeKey(report.spatial_cones.draft_regime)],
              ["Mesh", `${report.spatial_cones.elements} Q2 elements (${report.spatial_cones.dofs} DOFs)`],
            ]}
          />
          {Object.keys(report.spatial_cones.probes).length > 0 && (
            <div className="spatial-probes" style={{ display: "grid", gridTemplateColumns: "repeat(3, minmax(0, 1fr))", gap: "0.4rem", marginTop: "0.5rem" }}>
              {Object.entries(report.spatial_cones.probes).map(([loc, val]) => (
                <div key={loc} className="pill" style={{ justifyContent: "space-between", display: "flex" }}>
                  <span>{humanizeKey(loc)}</span>
                  <strong>c/{val.toFixed(2)}</strong>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {report.firing_summary && report.firing_series && (
        <section>
          <h3>Transient Firing Curve</h3>
          <V2FiringChart summary={report.firing_summary} points={report.firing_series} />
        </section>
      )}

      <section>
        <h3>Statics</h3>
        {statics ? (
          <>
            <Rows rows={staticsRows} />
            <StepsDetails steps={statics.steps} summary="Statics provenance" />
          </>
        ) : (
          <p className="muted">Not modelled.</p>
        )}
      </section>

      <section>
        <h3>Heat</h3>
        {heat ? (
          <>
            <Rows rows={heatRows} />
            {energyItems.length > 0 && (
              <div className="energy-breakdown">
                <h4>Energy breakdown</h4>
                <ul className="energy-bars">
                  {energyItems.map(([key, val, unit]) => {
                    const pct = (val / energyTotal) * 100;
                    return (
                      <li key={key}>
                        <div className="energy-bar-head">
                          <span>{humanizeKey(key)}</span>
                          <span>
                            {formatValue(val, unit, units)} ({pct.toFixed(0)}%)
                          </span>
                        </div>
                        <div className="energy-bar-track">
                          <div className="energy-bar-fill" style={{ width: `${pct.toFixed(1)}%` }} />
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
            <StepsDetails steps={heat.steps} summary="Heat provenance" />
          </>
        ) : (
          <p className="muted">Not modelled.</p>
        )}
      </section>

      <section>
        <h3>Missing or unmodelled inputs</h3>
        {missing.length === 0 ? (
          <p className="muted">None: the design gives everything this analysis asks for.</p>
        ) : (
          <>
            <p className="guide-note">
              {missing.length === 1
                ? "One value is left open in this design, so the part of the analysis that needs it is skipped."
                : `${missing.length} values are left open in this design, so the parts of the analysis that need them are skipped.`}{" "}
              Give them on the Visual Form or in the YAML and save, and those parts are worked out.
            </p>
            <MissingList items={missing.slice(0, MISSING_SHOWN)} />
            {missing.length > MISSING_SHOWN && (
              <details className="v2-missing-details">
                <summary>Show the other {missing.length - MISSING_SHOWN}</summary>
                <MissingList items={missing.slice(MISSING_SHOWN)} />
              </details>
            )}
          </>
        )}
      </section>

      {report.choices && report.choices.length > 0 && (
        <section>
          <h3>Explicit Resolved Choices</h3>
          <details className="working">
            <summary>Show {report.choices.length} explicit engineering choices</summary>
            <table>
              <thead>
                <tr>
                  <th>Path</th>
                  <th>Value</th>
                  <th>Basis</th>
                  <th>Source</th>
                </tr>
              </thead>
              <tbody>
                {report.choices.map((c, idx) => (
                  <tr key={`${c.path}-${idx}`}>
                    <td><code>{c.path}</code></td>
                    <td>{String(c.value)}{c.unit ? ` ${c.unit}` : ""}</td>
                    <td>{c.basis}</td>
                    <td className="muted">{c.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </section>
      )}

      {report.sensitivity && report.sensitivity.length > 0 && (
        <section>
          <h3>Choice Sensitivity (Morris Screening)</h3>
          <dl className="rows">
            {report.sensitivity.map((s) => (
              <div key={s.path}>
                <dt>{s.label}</dt>
                <dd>
                  μ* = {s.mu_star.toFixed(2)} {s.unit} (band {s.low_value.toFixed(2)}–{s.high_value.toFixed(2)} {s.unit})
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      {report.steps.length > 0 && (
        <section>
          <h3>Provenance</h3>
          <StepsDetails steps={report.steps} summary="All steps" />
        </section>
      )}
    </div>
  );
}
